"""
    Regression tests for the Mythos 2026-12 findings (MYT-054, MYT-152,
    MYT-373, MYT-566, MYT-748, MYT-863).

    A real XAPI host cannot be reached here; the suite's MockXapiTransport
    models the documented XAPI behaviour each finding depends on (task
    refs from ``Async.*``, XML-RPC encoded task results, ``get_by_uuid`` /
    ``get_uuid`` for every class, and the VCPU constraint).
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from ccai import testbase


import socket
import threading
import time

from typing import List


from ccai.interfaces.itaskhandle import TaskState

from ccai.interop.xen.apigroups.tasksgroup import decode_task_result
from ccai.interop.xen.aspectsxen import AspectsXapi
from ccai.interop.xen.exceptions.xenexceptions import XenError
from ccai.interop.xen.session.xensessioncredential import (
    XenSessionCredential
)
from ccai.interop.xen.specs.xenvmclonespec import XenVmCloneSpec
from ccai.interop.xen.xenclient import XenClient

from ._mockxapi import MockXapiTransport


FAST = AspectsXapi(completion_interval=0.001, completion_timeout=2.0,
                   max_attempts=3)


def _credential() -> XenSessionCredential:
    rtnval = XenSessionCredential(master_url="https://xen-master.lab",
                                  username="root", password="secret-value")
    return rtnval


def _client(transport: MockXapiTransport) -> XenClient:
    rtnval = XenClient(credential=_credential(),
                       transport_factory=lambda *, master_url: transport,
                       aspects=FAST)
    return rtnval


def _seed_vm_with_disk(transport: MockXapiTransport) -> None:
    transport.vms["vm-uuid-a"] = {
        "uuid": "vm-uuid-a", "name_label": "run-vm", "name_description": "",
        "power_state": "Halted", "VCPUs_max": 1,
        "memory_static_max": 1073741824, "is_a_template": False,
        "is_control_domain": False, "is_a_snapshot": False,
        "other_config": {}, "tags": []}
    transport.vdis["vdi-uuid-a"] = {
        "uuid": "vdi-uuid-a", "name_label": "data", "name_description": "",
        "SR": "OpaqueRef:sr-uuid-1", "virtual_size": 1024}
    transport.vbds["vbd-uuid-a"] = {
        "uuid": "vbd-uuid-a", "VM": "OpaqueRef:vm-uuid-a",
        "VDI": "OpaqueRef:vdi-uuid-a", "userdevice": "1",
        "bootable": False}
    transport.vifs["vif-uuid-a"] = {
        "uuid": "vif-uuid-a", "VM": "OpaqueRef:vm-uuid-a",
        "network": "OpaqueRef:net-uuid-1", "device": "0",
        "MAC": "aa:bb:cc:dd:ee:ff"}
    return


# MYT-054 -------------------------------------------------------------------

def test_myt054_destroy_known_vm_on_fresh_client_destroys_it():
    transport = MockXapiTransport()
    _seed_vm_with_disk(transport)
    client = _client(transport)

    client.Vms.destroy(vm_uuid="vm-uuid-a", aspects=FAST)

    assert "vm-uuid-a" not in transport.vms, transport.calls
    return


def test_myt054_delete_known_vdi_on_fresh_client_deletes_it():
    transport = MockXapiTransport()
    _seed_vm_with_disk(transport)
    client = _client(transport)

    client.Vdi.delete(vdi_uuid="vdi-uuid-a", aspects=FAST)

    assert "vdi-uuid-a" not in transport.vdis, transport.calls
    return


def test_myt054_detach_known_vbd_and_vif_on_fresh_client():
    transport = MockXapiTransport()
    _seed_vm_with_disk(transport)
    client = _client(transport)

    client.Vbds.detach(vbd_uuid="vbd-uuid-a", aspects=FAST)
    client.Vifs.detach(vif_uuid="vif-uuid-a", aspects=FAST)

    assert "vbd-uuid-a" not in transport.vbds, transport.calls
    assert "vif-uuid-a" not in transport.vifs, transport.calls
    return


def test_myt054_destroy_absent_vm_is_noop_after_lookup():
    transport = MockXapiTransport()
    client = _client(transport)

    client.Vms.destroy(vm_uuid="vm-never-seen", aspects=FAST)

    assert "VM.get_by_uuid" in transport.calls
    assert "VM.destroy" not in transport.calls
    return


def test_myt054_lookup_faults_other_than_absence_raise():

    class _DeniedTransport(MockXapiTransport):
        def _op_VM_get_by_uuid(self, args):
            from ._mockxapi import _fail
            return _fail("PERMISSION_DENIED", "VM.get_by_uuid")

    client = _client(_DeniedTransport())
    with testbase.raises(XenError):
        client.Vms.destroy(vm_uuid="vm-uuid-a", aspects=FAST)
    return


# MYT-152 -------------------------------------------------------------------

def test_myt152_start_handle_wait_succeeds_with_task_ref():
    transport = MockXapiTransport()
    _seed_vm_with_disk(transport)
    client = _client(transport)
    client.Vms.list(aspects=FAST)

    handle = client.Vms.start(vm_uuid="vm-uuid-a", aspects=FAST)
    assert handle is not None
    # Async.* return a task ref (xen-api wire-protocol.md).
    assert handle.task_id().startswith("OpaqueRef:")
    result = handle.wait(aspects=FAST)

    assert result.state == TaskState.SUCCEEDED, result
    return


def test_myt152_tasks_accept_uuid_or_ref():
    transport = MockXapiTransport()
    client = _client(transport)
    task_uuid = transport._make_task(status="success")

    by_uuid = client.Tasks.get_status(task_uuid=task_uuid, aspects=FAST)
    by_ref = client.Tasks.get_status(
        task_uuid="OpaqueRef:{}".format(task_uuid), aspects=FAST)

    assert by_uuid.status == "success"
    assert by_ref.status == "success"
    assert "task.get_by_uuid" in transport.calls
    assert transport.calls.count("task.get_by_uuid") == 1
    return


# MYT-373 -------------------------------------------------------------------

def test_myt373_vbds_list_reports_vdi_uuid_after_only_vms_list():
    transport = MockXapiTransport()
    _seed_vm_with_disk(transport)
    client = _client(transport)
    client.Vms.list(aspects=FAST)

    vbds = client.Vbds.list(vm_uuid="vm-uuid-a", aspects=FAST)

    assert len(vbds) == 1
    assert vbds[0].vdi_uuid == "vdi-uuid-a", vbds
    return


def test_myt373_vbds_list_on_fresh_client_filters_by_vm():
    transport = MockXapiTransport()
    _seed_vm_with_disk(transport)
    client = _client(transport)

    vbds = client.Vbds.list(vm_uuid="vm-uuid-a", aspects=FAST)

    assert [v.uuid for v in vbds] == ["vbd-uuid-a"], vbds
    assert vbds[0].vm_uuid == "vm-uuid-a"
    return


def test_myt373_vifs_list_on_fresh_client_resolves_network():
    transport = MockXapiTransport()
    _seed_vm_with_disk(transport)
    client = _client(transport)

    vifs = client.Vifs.list(vm_uuid="vm-uuid-a", aspects=FAST)

    assert [v.uuid for v in vifs] == ["vif-uuid-a"], vifs
    assert vifs[0].network_uuid == "net-uuid-1"
    return


def test_myt373_vdi_list_on_fresh_client_filters_by_sr():
    transport = MockXapiTransport()
    _seed_vm_with_disk(transport)
    client = _client(transport)

    vdis = client.Vdi.list(sr_uuid="sr-uuid-1", aspects=FAST)
    other = client.Vdi.list(sr_uuid="sr-uuid-other", aspects=FAST)

    assert [v.uuid for v in vdis] == ["vdi-uuid-a"], vdis
    assert vdis[0].sr_uuid == "sr-uuid-1"
    assert other == []
    return


def test_myt373_list_pifs_excludes_other_hosts_on_fresh_client():
    transport = MockXapiTransport()
    client = _client(transport)

    pifs = client.Networks.list_pifs(host_uuid="host-uuid-other",
                                     aspects=FAST)

    assert pifs == [], pifs
    return


def test_myt373_list_pifs_on_fresh_client_resolves_host_and_network():
    transport = MockXapiTransport()
    client = _client(transport)

    pifs = client.Networks.list_pifs(host_uuid="host-uuid-1", aspects=FAST)

    assert len(pifs) == 1
    assert pifs[0].host_uuid == "host-uuid-1"
    assert pifs[0].network_uuid == "net-uuid-1"
    return


# MYT-566 -------------------------------------------------------------------

def test_myt566_clone_uses_unwrapped_task_result_ref():
    transport = MockXapiTransport()
    client = _client(transport)
    client.Vms.list(aspects=FAST)

    spec = XenVmCloneSpec(name_label="clone-1", name_description="d")
    vm, _ = client.Vms.clone_from_template(template_uuid="tmpl-uuid-1",
                                           spec=spec, aspects=FAST)

    assert vm.name_label == "clone-1"
    assert vm.name_description == "d"
    return


def test_myt566_decode_task_result_shapes():
    assert decode_task_result(
        result="<value>OpaqueRef:vm-1</value>") == "OpaqueRef:vm-1"
    assert decode_task_result(
        result="<value><string>OpaqueRef:vm-2</string></value>") \
        == "OpaqueRef:vm-2"
    assert decode_task_result(result="") is None
    assert decode_task_result(result=None) is None
    assert decode_task_result(result="OpaqueRef:bare") == "OpaqueRef:bare"
    return


# MYT-748 -------------------------------------------------------------------

def test_myt748_default_transport_honours_connection_timeout():
    # Loopback listener that accepts and never answers.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    port = listener.getsockname()[1]
    held: List[socket.socket] = []

    def _accept_and_hold() -> None:
        try:
            while True:
                conn, _ = listener.accept()
                held.append(conn)
        except OSError:
            return

    acceptor = threading.Thread(target=_accept_and_hold, daemon=True)
    acceptor.start()

    aspects = AspectsXapi(completion_interval=0.01, completion_timeout=1.0,
                          connection_timeout=0.5, max_attempts=1)
    client = XenClient(
        credential=XenSessionCredential(
            master_url="http://127.0.0.1:{}".format(port),
            username="root", password="secret-value"),
        aspects=aspects)
    outcome = {"done": False, "error": None}

    def _call() -> None:
        try:
            client.Vms.list(aspects=aspects)
        except Exception as xcpt:
            outcome["error"] = xcpt
        outcome["done"] = True

    caller = threading.Thread(target=_call, daemon=True)
    started = time.monotonic()
    caller.start()
    caller.join(timeout=5.0)
    elapsed = time.monotonic() - started

    listener.close()
    for conn in held:
        conn.close()

    assert outcome["done"] is True, \
        "XAPI call still blocked after {:.1f}s with connection_timeout=0.5" \
        .format(elapsed)
    assert outcome["error"] is not None
    return


# MYT-863 -------------------------------------------------------------------

def test_myt863_clone_can_lower_vcpus_below_template():
    transport = MockXapiTransport()
    template = transport.vms["tmpl-uuid-1"]
    template["VCPUs_max"] = 4
    template["VCPUs_at_startup"] = 4
    client = _client(transport)
    client.Vms.list(aspects=FAST)

    spec = XenVmCloneSpec(name_label="clone-2", vcpus_max=2)
    vm, _ = client.Vms.clone_from_template(template_uuid="tmpl-uuid-1",
                                           spec=spec, aspects=FAST)

    assert vm.name_label == "clone-2"
    assert vm.vcpus_max == 2
    clone = transport.vms[vm.uuid]
    assert clone["VCPUs_at_startup"] == 2
    return


def test_myt863_clone_can_raise_vcpus_above_template():
    transport = MockXapiTransport()
    client = _client(transport)
    client.Vms.list(aspects=FAST)

    spec = XenVmCloneSpec(name_label="clone-3", vcpus_max=8)
    vm, _ = client.Vms.clone_from_template(template_uuid="tmpl-uuid-1",
                                           spec=spec, aspects=FAST)

    clone = transport.vms[vm.uuid]
    assert clone["VCPUs_max"] == 8
    assert clone["VCPUs_at_startup"] == 8
    return

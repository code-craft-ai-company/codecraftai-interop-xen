"""
    .. module:: tasksgroup
    :platform: Darwin, Linux, Unix, Windows
    :synopsis: TasksGroup — XAPI task status enumeration consumed by
        :class:`XenTaskHandle`.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import xmlrpc.client

from typing import Any

from ccai.interop.xen.aspectsxen import AspectsXapi, DEFAULT_XEN_ASPECTS
from ccai.interop.xen.apigroups.basegroup import BaseGroup
from ccai.interop.xen.model.xentaskstatus import PENDING, XenTaskStatus


# Prefix of every XAPI opaque reference.
OPAQUE_REF_PREFIX = "OpaqueRef:"


def decode_task_result(*, result: Any) -> Any:
    """
        Decode an XAPI task ``result`` field into its value.

        XAPI stores a completed task's result as the XML-RPC encoding of the
        value (``<value>OpaqueRef:...</value>`` for a ref).  A result that is
        not XML-RPC encoded (empty, or already a bare value) is returned
        unchanged; an empty string becomes None.

        :param result: The raw ``result`` field of a task record.

        :returns: The decoded value, or None when the task has no result.
    """
    if not isinstance(result, str):
        rtnval = result
        return rtnval

    stripped = result.strip()
    if len(stripped) == 0:
        rtnval = None
        return rtnval

    if not stripped.startswith("<value"):
        rtnval = result
        return rtnval

    document = ("<?xml version='1.0'?><methodResponse><params><param>"
                "{}</param></params></methodResponse>".format(stripped))
    params, _ = xmlrpc.client.loads(document)
    rtnval = params[0] if len(params) > 0 else None
    return rtnval


class TasksGroup(BaseGroup):
    """
        XAPI ``task`` object-class operations.

        ``Async.*`` XAPI calls return a task *reference*
        (``OpaqueRef:...``), not a uuid.  For compatibility the public
        parameter keeps the name ``task_uuid`` but accepts either form: a
        value starting with ``OpaqueRef:`` is used as the task ref directly,
        anything else is looked up with ``task.get_by_uuid``.
    """

    def _task_ref(self, *, task_uuid: str, aspects: AspectsXapi) -> str:
        """
            Return the task ref for a task uuid or task ref.

            :param task_uuid: A task uuid or a task opaque ref.
            :param aspects: Behaviour controls.

            :returns: The task opaque ref.
        """
        if task_uuid.startswith(OPAQUE_REF_PREFIX):
            rtnval = task_uuid
            return rtnval
        rtnval = self._call(method_path="task.get_by_uuid",
                            args=[task_uuid], aspects=aspects)
        return rtnval

    def get_status(self, *, task_uuid: str,
                   aspects: AspectsXapi = DEFAULT_XEN_ASPECTS
                   ) -> XenTaskStatus:
        """
            Fetch the current status of an XAPI task.

            The task ``result`` is decoded from its XML-RPC encoding (see
            :func:`decode_task_result`), so for a ``VM.clone`` task it is the
            bare ``OpaqueRef:...`` of the clone.

            :param task_uuid: The task uuid, or the task ref returned by an
                              ``Async.*`` call.
            :param aspects: Behaviour controls.

            :returns: A :class:`XenTaskStatus` snapshot.
        """
        task_ref = self._task_ref(task_uuid=task_uuid, aspects=aspects)
        record = self._call(method_path="task.get_record", args=[task_ref],
                             aspects=aspects)

        status = PENDING
        progress = 0.0
        result = None
        error_info = None
        if isinstance(record, dict):
            status = record.get("status", PENDING)
            progress = float(record.get("progress", 0.0))
            result = decode_task_result(result=record.get("result", None))
            error_info = record.get("error_info", None)

        rtnval = XenTaskStatus(
            uuid=task_uuid, status=status, progress=progress,
            result=result, error_info=error_info,
        )
        return rtnval

    def cancel(self, *, task_uuid: str,
               aspects: AspectsXapi = DEFAULT_XEN_ASPECTS) -> None:
        """
            Request cancellation of an XAPI task.

            :param task_uuid: The task uuid, or the task ref returned by an
                              ``Async.*`` call, to cancel.
            :param aspects: Behaviour controls.
        """
        task_ref = self._task_ref(task_uuid=task_uuid, aspects=aspects)
        self._call(method_path="task.cancel", args=[task_ref],
                   aspects=aspects)
        return

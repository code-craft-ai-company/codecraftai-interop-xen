"""
    .. module:: basegroup
    :platform: Darwin, Linux, Unix, Windows
    :synopsis: BaseGroup — common base for the XAPI client API groups,
        carrying the session manager and ref resolver.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


from typing import Any, List, Optional

from ccai.interop.xen.aspectsxen import AspectsXapi
from ccai.interop.xen.exceptions.xenexceptions import (
    is_handle_invalid, is_uuid_invalid, XenError
)
from ccai.interop.xen.refs.refresolver import RefResolver
from ccai.interop.xen.session.xensessionmanager import XenSessionManager


# The XAPI null reference (e.g. the VDI of an empty CD drive VBD).
NULL_REF = "OpaqueRef:NULL"


class BaseGroup:
    """
        Common base for XAPI client API groups.

        Holds the shared :class:`XenSessionManager` (which owns the XML-RPC
        transport) and the shared :class:`RefResolver` (opaque-ref/uuid
        translation cache).  Subclasses dispatch XAPI calls through
        :meth:`_call` and resolve refs through the resolver.
    """

    def __init__(self, *, session_manager: XenSessionManager,
                 resolver: RefResolver) -> None:
        """
            Construct a BaseGroup.

            :param session_manager: The shared XenSessionManager.
            :param resolver: The shared RefResolver.
        """
        self._session_manager: XenSessionManager = session_manager
        self._resolver: RefResolver = resolver
        return

    def _call(self, *, method_path: str, args: List[Any],
              aspects: AspectsXapi) -> Any:
        """
            Dispatch an XAPI XML-RPC call through the session manager.

            :param method_path: Dotted XAPI method path.
            :param args: Positional XAPI arguments after the session ref.
            :param aspects: Behaviour controls.

            :returns: The unwrapped XAPI ``Value`` payload.
        """
        rtnval = self._session_manager.dispatch(
            method_path=method_path, args=args, aspects=aspects)
        return rtnval

    def _record_ref(self, *, opaque_ref: str, record: Any) -> None:
        """
            Record the opaque-ref/uuid pairing for a fetched XAPI record.

            :param opaque_ref: The XAPI opaque reference.
            :param record: The XAPI record dict carrying a ``uuid`` field.
        """
        if isinstance(record, dict):
            uuid = record.get("uuid", None)
            if uuid is not None:
                self._resolver.remember(opaque_ref=opaque_ref, uuid=uuid)
        return

    def _resolve_ref(self, *, xapi_class: str, uuid: str,
                     aspects: AspectsXapi) -> Optional[str]:
        """
            Translate a uuid to its opaque ref, asking XAPI on a cache miss.

            The resolver only knows pairs this client has already observed;
            a uuid from another client, a previous run, or a different
            enumeration is looked up with ``<xapi_class>.get_by_uuid`` and
            remembered.

            :param xapi_class: The XAPI object class (``VM``, ``VDI``, ...).
            :param uuid: The object uuid.
            :param aspects: Behaviour controls.

            :returns: The opaque ref, or None when no such object exists
                      (``UUID_INVALID`` / ``HANDLE_INVALID``).
            :raises: XenError for any other XAPI fault.
        """
        cached = self._resolver.maybe_ref_for(uuid=uuid)
        if cached is not None:
            rtnval = cached
            return rtnval

        try:
            opaque_ref = self._call(
                method_path="{}.get_by_uuid".format(xapi_class),
                args=[uuid], aspects=aspects)
        except XenError as xerr:
            # Only "no such object" means absent; any other fault is real.
            if is_uuid_invalid(xerr) or is_handle_invalid(xerr):
                rtnval = None
                return rtnval
            raise

        self._resolver.remember(opaque_ref=opaque_ref, uuid=uuid)
        rtnval = opaque_ref
        return rtnval

    def _resolve_uuid(self, *, xapi_class: str, opaque_ref: Optional[str],
                      aspects: AspectsXapi) -> Optional[str]:
        """
            Translate an opaque ref to its uuid, asking XAPI on a cache miss
            with ``<xapi_class>.get_uuid``.

            :param xapi_class: The XAPI object class (``VM``, ``VDI``, ...).
            :param opaque_ref: The opaque ref; None and ``OpaqueRef:NULL``
                               resolve to None without a call.
            :param aspects: Behaviour controls.

            :returns: The uuid, or None for a null or no-longer-valid ref.
            :raises: XenError for any XAPI fault other than HANDLE_INVALID.
        """
        if opaque_ref is None or opaque_ref == NULL_REF:
            rtnval = None
            return rtnval

        cached = self._resolver.maybe_uuid_for(opaque_ref=opaque_ref)
        if cached is not None:
            rtnval = cached
            return rtnval

        try:
            uuid = self._call(
                method_path="{}.get_uuid".format(xapi_class),
                args=[opaque_ref], aspects=aspects)
        except XenError as xerr:
            if is_handle_invalid(xerr):
                rtnval = None
                return rtnval
            raise

        self._resolver.remember(opaque_ref=opaque_ref, uuid=uuid)
        rtnval = uuid
        return rtnval

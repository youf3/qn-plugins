import json
import logging
from quantnet_controller.common.plugin import Path, PluginType, ProtocolPlugin
from quantnet_controller.common.request import RequestManager, RequestParameter, RequestType
from quantnet_mq import Code
from quantnet_mq.schema.models import BSMNode, QNode, Status as responseStatus, longlived

logger = logging.getLogger(__name__)

_EXP_NAME_MAP = {
    "entanglement": "Long-Lived Entanglement",
    "spg": "Long-Lived Photon Source",
    "shared_monitor": "Long-Lived Shared Monitor",
    "shared_resident": "Long-Lived Shared Resident",
    "bsm": "Long-Lived BSM Stability",
}


def _unwrap(val, default=None):
    if val is None:
        return default
    return getattr(val, "_value", val)


def _to_plain(obj):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "serialize"):
        return json.loads(obj.serialize())
    if hasattr(obj, "as_dict"):
        return obj.as_dict()
    return dict(obj)


class LongLived(ProtocolPlugin):
    """Protocol plugin dedicated to long-lived experiments."""

    def __init__(self, context):
        super().__init__("longlived", PluginType.PROTOCOL, context)
        self._client_commands = []
        self._server_commands = [
            ("longlivedRequest", self.handle_longlived_request, "quantnet_mq.schema.models.longlived.longlivedRequest"),
            ("longlivedQuery", self.handle_longlived_query, "quantnet_mq.schema.models.longlived.longlivedQuery"),
        ]
        self._msg_commands = []
        self.ctx = context
        self.request_manager = RequestManager(
            context, plugin_schema=longlived.longlivedRequest, request_type=RequestType.EXPERIMENT
        )

    def initialize(self):
        pass

    def destroy(self):
        pass

    def reset(self):
        pass

    def _validate_and_resolve_exp(self, req):
        nodes = [str(n) for n in (getattr(req.payload, "nodes", None) or [])]
        if not nodes:
            raise ValueError("At least one node must be specified")

        raw_type = _unwrap(getattr(req.payload, "expType", None), None)
        exp_type = str(raw_type) if raw_type else ("shared_monitor" if len(nodes) == 1 else "entanglement")
        if exp_type not in _EXP_NAME_MAP:
            raise ValueError(f"Unsupported expType: {exp_type}")

        node_objs = self.ctx.rm.get_nodes(*nodes)
        exp_name = _EXP_NAME_MAP[exp_type]
        if exp_type == "bsm":
            for n in node_objs:
                if n.systemSettings.type not in (QNode.__title__, BSMNode.__title__):
                    raise ValueError(f"Node {n.systemSettings.ID} is not a QNode or BSMNode")
            if len(nodes) not in (2, 3):
                raise ValueError("bsm requires 2 or 3 nodes")
        else:
            for n in node_objs:
                if n.systemSettings.type != QNode.__title__:
                    raise ValueError(f"Node {n.systemSettings.ID} is not a QNode")
            if exp_type in ("shared_monitor", "shared_resident") and len(nodes) != 1:
                raise ValueError(f"{exp_type} requires exactly 1 QNode")
            if exp_type == "entanglement" and len(nodes) != 2:
                raise ValueError("entanglement requires 2 QNodes")
            if exp_type == "spg":
                if len(nodes) not in (1, 2):
                    raise ValueError("spg requires 1 or 2 QNodes")
                exp_name = (
                    "Long-Lived Single Photon Source" if len(nodes) == 1 else "Long-Lived Photon Source"
                )

        return exp_type, exp_name, nodes, node_objs

    async def handle_longlived_request(self, request):
        """Submit a long-lived experiment with explicit schedule parameters."""
        llreq = longlived.longlivedRequest(**request)
        logger.info(f"Received longlived request: {llreq.serialize()}")

        try:
            exp_type, exp_name, nodes, node_objs = self._validate_and_resolve_exp(llreq)
        except Exception as exc:
            logger.error(f"Invalid longlived request: {exc}")
            return longlived.longlivedResponse(
                status=responseStatus(
                    code=Code.INVALID_ARGUMENT.value,
                    value=Code.INVALID_ARGUMENT.name,
                    message=str(exc),
                )
            )

        try:
            if exp_type == "entanglement" or (exp_type == "bsm" and len(nodes) == 2):
                p = await self.ctx.router.find_path(nodes[0], nodes[1])
                path = p.to_node_ids()
            else:
                path = Path(node_objs).to_node_ids()
            logger.info(f"Found valid resources for {exp_name}: {path}")
        except Exception as exc:
            logger.error(f"Could not find valid resources: {exc}")
            return longlived.longlivedResponse(
                status=responseStatus(
                    code=Code.INVALID_ARGUMENT.value,
                    value=Code.INVALID_ARGUMENT.name,
                    message=str(exc),
                )
            )

        schedule_dict = _to_plain(getattr(llreq.payload, "schedule", None))
        owner = getattr(llreq.payload, "owner", None)
        if owner is not None:
            owner = str(_unwrap(owner, None))

        parameters = RequestParameter(exp_name=exp_name, path=path, schedule=schedule_dict)
        req = self.request_manager.new_request(payload=llreq, parameters=parameters, owner=owner)
        rc = await self.request_manager.noSchedule(req, blocking=True)

        msg = req.error if getattr(req, "error", None) else f"Path: {path}"
        return longlived.longlivedResponse(
            status=responseStatus(code=rc.value, value=Code(rc).name, message=msg),
            rtype=str(llreq.cmd),
            rid=req.id,
        )

    async def handle_longlived_query(self, request):
        """Query status/summary/ticks or invoke pause/resume/cancel on a long-lived experiment."""
        payload = longlived.longlivedQuery(**request)
        logger.info(f"Received longlived query: {payload.serialize()}")

        rid = None
        try:
            rid = str(payload.payload.rid)
            action = str(_unwrap(getattr(payload.payload, "action", None), None) or "status")
            mgr = getattr(self.ctx, "long_lived_mgr", None)

            if action == "status":
                req = await self.request_manager.get_request(rid, include_result=True)
                if req is None:
                    return longlived.longlivedResponse(
                        status=responseStatus(
                            code=Code.NOT_FOUND.value,
                            value=Code.NOT_FOUND.name,
                            message="Request ID not found",
                        ),
                        rid=rid,
                    )
                summary = req.result.get("summary") if isinstance(getattr(req, "result", None), dict) else None
                return longlived.longlivedResponse(
                    status=req.status,
                    rid=rid,
                    data=getattr(req, "experiment_data", None),
                    summary=summary,
                )

            if mgr is None:
                return longlived.longlivedResponse(
                    status=responseStatus(
                        code=Code.FAILED.value,
                        value=Code.FAILED.name,
                        message="Long-lived manager unavailable",
                    ),
                    rid=rid,
                )

            if action == "pause":
                rc, err = await mgr.pause(rid)
                return longlived.longlivedResponse(
                    status=responseStatus(code=rc.value, value=rc.name, message=err), rid=rid
                )
            if action == "resume":
                rc, err = await mgr.resume(rid)
                return longlived.longlivedResponse(
                    status=responseStatus(code=rc.value, value=rc.name, message=err), rid=rid
                )
            if action == "cancel":
                rc, err = await mgr.cancel(rid)
                return longlived.longlivedResponse(
                    status=responseStatus(code=rc.value, value=rc.name, message=err), rid=rid
                )
            if action == "ticks":
                limit = int(_unwrap(getattr(payload.payload, "limit", None), 100) or 100)
                offset = int(_unwrap(getattr(payload.payload, "offset", None), 0) or 0)
                since_raw = _unwrap(getattr(payload.payload, "since_seq", None), None)
                since_seq = int(since_raw) if since_raw is not None else None
                rc, ticks, total, summary = await mgr.get_ticks(
                    rid, limit=limit, offset=offset, since_seq=since_seq
                )
                return longlived.longlivedResponse(
                    status=responseStatus(code=rc.value, value=rc.name),
                    rid=rid,
                    ticks=ticks,
                    total=total,
                    summary=summary if isinstance(summary, dict) else {},
                )

            return longlived.longlivedResponse(
                status=responseStatus(
                    code=Code.INVALID_ARGUMENT.value,
                    value=Code.INVALID_ARGUMENT.name,
                    message=f"Unknown action: {action}",
                ),
                rid=rid,
            )
        except Exception as exc:
            logger.error(f"Failed longlived query for {rid}: {exc}")
            return longlived.longlivedResponse(
                status=responseStatus(
                    code=Code.INVALID_ARGUMENT.value,
                    value=Code.INVALID_ARGUMENT.name,
                    message=str(exc),
                ),
                rid=rid,
            )

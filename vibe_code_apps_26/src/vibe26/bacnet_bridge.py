"""Optional BACpypes3 mirror of lab replay points (writes → sim only)."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from .export_lab import load_lab_bundle

log = logging.getLogger(__name__)


async def _run_async(bundle_path: Path, argv: list[str] | None) -> None:
    from bacpypes3.app import Application
    from bacpypes3.argparse import SimpleArgumentParser
    from bacpypes3.local.analog import AnalogValueObject
    from bacpypes3.local.cmd import Commandable

    class CommandableAV(Commandable, AnalogValueObject):
        pass

    bundle = load_lab_bundle(bundle_path)
    args = SimpleArgumentParser().parse_args(argv)
    app = Application.from_args(args)
    objects: dict[str, CommandableAV] = {}
    n = 1
    for s in bundle.get("timeseries", {}).get("series", []):
        label = str(s.get("label") or s.get("role"))
        name = label.replace(" ", "-")[:40]
        last = float((s.get("values") or [0.0])[-1])
        obj = CommandableAV(
            objectIdentifier=("analogValue", n),
            objectName=name,
            presentValue=last,
            description=str(s.get("rdf_point_uri", ""))[:128],
        )
        app.add_object(obj)
        objects[name] = obj
        n += 1
        log.info("BACnet AV %s rdf=%s", name, s.get("rdf_point_uri"))

    async def ticker() -> None:
        idx = 0
        while True:
            for s in bundle.get("timeseries", {}).get("series", []):
                vals = s.get("values") or []
                if not vals:
                    continue
                label = str(s.get("label") or s.get("role"))
                name = label.replace(" ", "-")[:40]
                obj = objects.get(name)
                if obj is not None:
                    obj.presentValue = float(vals[idx % len(vals)])
            idx += 1
            await asyncio.sleep(5.0)

    asyncio.create_task(ticker())
    await asyncio.Future()


def run_bacnet_lab(bundle_path: Path, argv: list[str] | None = None) -> None:
    asyncio.run(_run_async(bundle_path, argv))
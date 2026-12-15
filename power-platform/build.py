"""Builds the files you import into Power Platform.

    python build.py --site https://yourschool.sharepoint.com/sites/CoffeeShop

Writes one import package per flow and CoffeeShop.msapp to dist/. Needs only Python 3.10+.
"""
import argparse
import json
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import flows

HERE = Path(__file__).parent
CONNECTORS = {"shared_sharepointonline": "SharePoint", "shared_teams": "Microsoft Teams"}
API = "/providers/Microsoft.PowerApps/apis/"


def stable_id(text):
    """The same ID on every build, so packages can be rebuilt and imported again."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "coffee-shop-order/" + text))


def write_zip(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            entry = zipfile.ZipInfo(name, datetime.now().timetuple()[:6])
            entry.filename = name  # ZipInfo turns backslashes into slashes on Windows
            entry.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(entry, content if isinstance(content, bytes) else json.dumps(content, indent=2, ensure_ascii=False))


def flow_package(name, definition, connectors, site):
    flow, now = stable_id(name), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    definition = json.loads(json.dumps(definition).replace("{SITE_URL}", site))
    api_ids = {c: stable_id(f"{name}/{c}/api") for c in connectors}
    connection_ids = {c: stable_id(f"{name}/{c}/connection") for c in connectors}
    resources = {flow: {
        "type": "Microsoft.Flow/flows", "suggestedCreationType": "New", "creationType": "Existing, New, Update",
        "details": {"displayName": name}, "configurableBy": "User", "hierarchy": "Root",
        "dependsOn": [*api_ids.values(), *connection_ids.values()]}}
    for c in connectors:
        details = {"displayName": CONNECTORS[c], "iconUri": ""}
        resources[api_ids[c]] = {
            "id": API + c, "name": c, "type": "Microsoft.PowerApps/apis", "suggestedCreationType": "Existing",
            "details": details, "configurableBy": "System", "hierarchy": "Child", "dependsOn": []}
        resources[connection_ids[c]] = {
            "type": "Microsoft.PowerApps/apis/connections", "suggestedCreationType": "Existing", "creationType": "Existing",
            "details": details, "configurableBy": "User", "hierarchy": "Child", "dependsOn": [api_ids[c]]}
    folder = f"Microsoft.Flow/flows/{flow}"
    return {
        "manifest.json": {
            "schema": "1.0",
            "details": {"displayName": name, "description": "Coffee Shop ordering", "createdTime": now,
                        "packageTelemetryId": stable_id(name + "/package"), "creator": "N/A", "sourceEnvironment": ""},
            "resources": resources},
        "Microsoft.Flow/flows/manifest.json": {"packageSchemaVersion": "1.0", "flowAssets": {"assetPaths": [flow]}},
        f"{folder}/definition.json": {
            "name": flow, "id": f"/providers/Microsoft.Flow/flows/{flow}", "type": "Microsoft.Flow/flows",
            "properties": {
                "apiId": API + "shared_logicflows", "displayName": name, "definition": definition,
                "connectionReferences": {c: {
                    "connectionName": c, "source": "Embedded", "id": API + c, "tier": "NotSpecified",
                    "apiName": c.removeprefix("shared_"), "isProcessSimpleApiReferenceConversionAlreadyDone": False}
                    for c in connectors},
                "flowFailureAlertSubscribed": False, "isManaged": False}},
        f"{folder}/apisMap.json": api_ids,
        f"{folder}/connectionsMap.json": connection_ids,
    }


def app_package():
    """The .msapp layout that `pac canvas pack --layout SourceCode` produces. It loads from the YAML in Src."""
    base, src = HERE / "app" / "base", HERE / "app" / "Src"
    files = {str(f.relative_to(base).as_posix()): f.read_bytes() for f in sorted(base.rglob("*.json"))}
    files |= {f"Src/{f.name}": f.read_bytes() for f in sorted(src.glob("*.pa.yaml"))}
    files["packed.json"] = {
        "PackedStructureVersion": "0.1", "LastPackedDateTimeUtc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"),
        "PackingClient": {"Name": "coffee-shop-order build.py", "Version": "1.0"}, "LoadConfiguration": {"LoadFromYaml": True}}
    # Power Apps files use backslashes in entry names.
    return {name.replace("/", "\\"): content for name, content in files.items()}


def build(site, out):
    site = site.strip().rstrip("/")
    if not re.fullmatch(r"https://[\w.-]+/(sites|teams)/[^/?#\"\\]+", site):
        raise SystemExit("--site must be the address of the SharePoint site itself, such as https://yourschool.sharepoint.com/sites/CoffeeShop")
    out.mkdir(parents=True, exist_ok=True)
    for name, (make, connectors) in flows.FLOWS.items():
        write_zip(out / f"{name}.zip", flow_package(name, make(), connectors, site))
    write_zip(out / "CoffeeShop.msapp", app_package())
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", required=True, help="address of the SharePoint site that holds the lists")
    parser.add_argument("--out", type=Path, default=HERE / "dist")
    args = parser.parse_args()
    print("Wrote", *sorted(p.name for p in build(args.site, args.out).iterdir()), "to", args.out)

import json
import re
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

sys.path[:0] = [str(Path(__file__).parents[1])]
import build  # noqa: E402
import flows  # noqa: E402

SITE = "https://school.sharepoint.com/sites/CoffeeShop"
TEMPLATES = {"Label": "label", "Classic/Button": "button", "Classic/TextInput": "text", "Gallery": "gallery",
             "GroupContainer": "groupContainer", "Rectangle": "rectangle", "Timer": "timer"}


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    return build.build(SITE + "/", tmp_path_factory.mktemp("dist"))


def read(path):
    with zipfile.ZipFile(path) as z:
        # zipfile turns backslashes into slashes on Windows only.
        return {n.replace("\\", "/"): z.read(n).decode("utf-8") for n in z.namelist()}


@pytest.mark.parametrize("name", flows.FLOWS)
def test_flow_package_is_consistent(dist, name):
    files = {k: json.loads(v) for k, v in read(dist / f"{name}.zip").items()}
    [flow] = files["Microsoft.Flow/flows/manifest.json"]["flowAssets"]["assetPaths"]
    folder = f"Microsoft.Flow/flows/{flow}/"
    resources, body = files["manifest.json"]["resources"], files[folder + "definition.json"]
    assert resources[flow]["details"]["displayName"] == body["properties"]["displayName"] == name
    assert all(d in resources for r in resources.values() for d in r["dependsOn"])
    mapped = [*files[folder + "apisMap.json"].values(), *files[folder + "connectionsMap.json"].values()]
    assert sorted(mapped) == sorted(resources[flow]["dependsOn"])
    text = json.dumps(body["properties"]["definition"])
    assert "SITE_URL" not in text and f'"dataset": "{SITE}"' in text
    used = set(re.findall(r'"connectionName": "(\w+)"', text))
    assert used == set(body["properties"]["connectionReferences"]) == set(files[folder + "apisMap.json"])


def test_site_address_is_checked(tmp_path):
    for bad in ("school.sharepoint.com", SITE + "/Lists/CoffeeMenu", "https://school.sharepoint.com"):
        with pytest.raises(SystemExit):
            build.build(bad, tmp_path)


def test_app_package_matches_its_templates(dist):
    files = read(dist / "CoffeeShop.msapp")
    assert json.loads(files["packed.json"])["LoadConfiguration"] == {"LoadFromYaml": True}
    templates = {t["Name"]: t for t in json.loads(files["References/Templates.json"])["UsedTemplates"]}
    names = []

    def check(items):
        for item in items:
            for name, c in item.items():
                kind, version = c["Control"].split("@")
                template = templates[TEMPLATES[kind]]
                known = set(re.findall(r"\bname=[\"']([A-Za-z]+)[\"']", template["Template"]))
                assert version == template["Version"] and not set(c["Properties"]) - known, name
                names.append(name)
                check(c.get("Children", []))
    check(yaml.safe_load(files["Src/MainScreen.pa.yaml"])["Screens"]["MainScreen"]["Children"])
    assert len(names) == len(set(names))
    runs = set(re.findall(r"(\w+)\.Run\(", files["Src/MainScreen.pa.yaml"]))
    assert runs == set(flows.FLOWS) - {"CoffeeSetup"}

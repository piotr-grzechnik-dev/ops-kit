"""Static deployment checks. Requires PyYAML only; never contacts Docker or a VPS."""

import ast
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        assert key not in result, f'Duplicate YAML key: {key}'
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def main():
    compose_path = ROOT / "compose/docker-compose.yml"
    source = compose_path.read_text()
    compose = yaml.load(source, Loader=UniqueLoader)
    assert set(compose["services"]) == {"n8n", "caddy"}
    n8n = compose["services"]["n8n"]
    assert "ports" not in n8n, "Never publish the editor port"
    assert n8n["tmpfs"] == ["/tmp:size=128m,mode=1777"]
    assert compose["services"]["caddy"]["ports"] == ["80:80", "443:443"]
    assert n8n["environment"]["N8N_DEFAULT_BINARY_DATA_MODE"] == "database"
    assert n8n["environment"]["N8N_EXECUTION_DATA_STORAGE_MODE"] == "database"
    assert n8n["environment"]["DB_TYPE"] == "sqlite"
    for service in compose["services"].values():
        assert service["read_only"] is True
        assert "no-new-privileges:true" in service["security_opt"]
        assert service["restart"] == "unless-stopped"
    env_text = (ROOT / "compose/.env.example").read_text()
    keys = re.findall(r"^([A-Z][A-Z0-9_]*)=", env_text, re.M)
    assert len(set(keys)) == len(keys)
    for key in keys:
        assert re.search(rf"^# {key}: .+", env_text, re.M), f"Missing explanation: {key}"
    referenced = set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)", source))
    assert referenced <= set(keys), referenced - set(keys)
    code = (ROOT / 'scripts/ops.py').read_text()
    ast.parse(code)
    runtime_keys = set(re.findall(r"(?:env|values)\[['\"]([A-Z][A-Z0-9_]*)['\"]\]", code))
    assert runtime_keys <= set(keys), runtime_keys - set(keys)
    assert set(keys) <= referenced | runtime_keys, f'Unused environment keys: {set(keys) - referenced - runtime_keys}'
    docs = (ROOT / 'docs/ZMIENNE.md').read_text()
    for key in keys:
        assert f'| `{key}` |' in docs, f'Missing table row: {key}'
    assert "basic_auth" in (ROOT / "compose/Caddyfile").read_text()
    for path in ROOT.rglob("*.yml"):
        if ".venv" not in path.parts:
            yaml.load(path.read_text(), Loader=UniqueLoader)
    ci = yaml.load((ROOT / '.github/workflows/ci.yml').read_text(), Loader=yaml.BaseLoader)
    assert set(ci['on']) == {'push', 'pull_request', 'workflow_dispatch'}
    assert ci['permissions'] == {'contents': 'read'}
    assert ci['jobs']['checks']['strategy']['matrix']['python'] == ['3.11', '3.12']
    assert any(step.get('run') == 'bash scripts/check.sh' for step in ci['jobs']['checks']['steps'])
    for doc in ROOT.rglob('*.md'):
        if '.venv' in doc.parts or '.git' in doc.parts:
            continue
        for link in re.findall(r'\]\(([^)#]+)(?:#[^)]*)?\)', doc.read_text()):
            if not re.match(r'[a-z]+:', link):
                assert (doc.parent / link).exists(), f'Broken local link in {doc.name}: {link}'
    print(f"PASS: Compose structure, YAML, {len(keys)} documented environment variables")


if __name__ == "__main__":
    main()

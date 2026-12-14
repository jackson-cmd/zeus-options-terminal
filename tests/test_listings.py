"""Files that directories read from the top of the repository: glama.json lets Glama's MCP
directory confirm the maintainer, and CITATION.cff gives GitHub's "Cite this repository" and
Zenodo's archive of each release their details, naming the project rather than a person; its doi
is the concept DOI that the DOI badge in both READMEs links to.
(server.json, for the MCP Registry, is in tests/test_mcp_registry.py.)"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_glama_claim_file_names_the_repository_owner():
    owner = re.search(r"github\.com/([\w-]+)/zeus-options-terminal", (ROOT / "pyproject.toml").read_text(encoding="utf-8"))[1]
    data = json.loads((ROOT / "glama.json").read_text(encoding="utf-8"))
    assert data == {"$schema": "https://glama.ai/mcp/schemas/server.json", "maintainers": [owner]}


def test_citation_names_the_project_not_a_person():
    text = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert "cff-version: 1.2.0" in text and "type: software" in text
    assert '  - name: "ZEUS Terminal contributors"' in text
    for key in ("given-names:", "family-names:", "email:", "orcid:", "affiliation:"):
        assert key not in text, key
    license_ = re.search(r'^license = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    assert f"license: {license_}" in text
    assert 'repository-code: "https://github.com/jackson-cmd/zeus-options-terminal"' in text


def test_readme_doi_badges_link_the_citation_doi():
    doi = re.search(r"^doi: (10\.5281/zenodo\.\d+)$", (ROOT / "CITATION.cff").read_text(encoding="utf-8"), re.M)[1]
    # shields.io, not zenodo.org/badge: GitHub's image proxy times out on Zenodo and shows a broken image
    badge = f"[![DOI](https://img.shields.io/badge/DOI-{doi.replace('/', '%2F')}-1082c3)](https://doi.org/{doi})"
    for name in ("README.md", "README_zh.md"):
        assert badge in (ROOT / name).read_text(encoding="utf-8"), name

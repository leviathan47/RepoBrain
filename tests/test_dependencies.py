import json
import pytest

from repodossier.analyzers.dependencies import detect_dependencies


def test_detect_python_requirements(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "fastapi==0.115.0\nuvicorn>=0.30.0\nrequests\n"
    )

    result = detect_dependencies(tmp_path)

    assert {
        "file": "requirements.txt",
        "ecosystem": "python",
        "dependency_count": 3,
    } in result["manifests"]
    dependency_names = {dependency["name"] for dependency in result["dependencies"]}
    assert {"fastapi", "uvicorn"} <= dependency_names


def test_detect_javascript_dependencies(tmp_path):
    package = {
        "dependencies": {
            "react": "^18.0.0",
            "express": "^4.0.0"
        },
        "devDependencies": {
            "vite": "^5.0.0"
        }
    }

    (tmp_path / "package.json").write_text(json.dumps(package))

    result = detect_dependencies(tmp_path)

    assert {
        "file": "package.json",
        "ecosystem": "javascript",
        "dependency_count": 3,
    } in result["manifests"]
    dependency_names = {dependency["name"] for dependency in result["dependencies"]}
    assert {"react", "express", "vite"} <= dependency_names


def test_detect_bom_prefixed_package_json(tmp_path):
    (tmp_path / "package.json").write_text(
        '{"dependencies":{"express":"^4.0.0"}}',
        encoding="utf-8-sig",
    )

    result = detect_dependencies(tmp_path)

    assert {item["name"] for item in result["dependencies"]} == {"express"}
    assert {item["name"] for item in result["frameworks"]} == {"Express"}


def test_detect_pyproject_dependencies(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        """
[project]
dependencies = ["fastapi", "pydantic"]
"""
    )

    result = detect_dependencies(tmp_path)

    assert {
        "file": "pyproject.toml",
        "ecosystem": "python",
        "dependency_count": 2,
    } in result["manifests"]
    dependency_names = {dependency["name"] for dependency in result["dependencies"]}
    assert {"fastapi", "pydantic"} <= dependency_names


def test_detect_cargo_dependencies(tmp_path):
    (tmp_path / "Cargo.toml").write_text(
        """
[dependencies]
serde = "1.0"
tokio = "1.0"
"""
    )

    result = detect_dependencies(tmp_path)

    assert {
        "file": "Cargo.toml",
        "ecosystem": "rust",
        "dependency_count": 2,
    } in result["manifests"]
    dependency_names = {dependency["name"] for dependency in result["dependencies"]}
    assert {"serde", "tokio"} <= dependency_names


def test_empty_repository(tmp_path):
    result = detect_dependencies(tmp_path)

    assert result["manifests"] == []
    assert result["dependencies"] == []


def test_detects_common_manifests_and_major_libraries(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "fastapi==0.115.0\npandas>=2.0\n",
        encoding="utf-8",
    )
    (tmp_path / "go.mod").write_text(
        "module example/app\n\ngo 1.22\n\nrequire (\n"
        "\tgithub.com/gin-gonic/gin v1.10.0\n)\n",
        encoding="utf-8",
    )

    result = detect_dependencies(tmp_path)

    assert {item["name"] for item in result["frameworks"]} == {
        "FastAPI",
        "Gin",
    }
    assert [item["name"] for item in result["libraries"]] == ["pandas"]
    assert {item["file"] for item in result["manifests"]} == {
        "requirements.txt",
        "go.mod",
    }


def test_skips_malformed_and_gitignored_manifests(tmp_path, caplog):
    (tmp_path / ".gitignore").write_text("package.json\n", encoding="utf-8")
    (tmp_path / "package.json").write_text("{invalid json", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        "[project]\ndependencies = [\n",
        encoding="utf-8",
    )

    result = detect_dependencies(tmp_path)

    assert result["manifests"] == []
    assert "Unable to parse dependency manifest pyproject.toml" in caplog.text


def test_does_not_read_secret_named_requirement_files(tmp_path):
    secret_manifest = tmp_path / "requirements-secrets.txt"
    secret_manifest.write_text("password=do-not-report", encoding="utf-8")

    result = detect_dependencies(tmp_path)

    assert result["manifests"] == []


def test_redacts_credentials_from_dependency_metadata(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {
                    "private-package": (
                        "https://developer:ghp_abcdefghijklmnopqrstuvwxyz1234"
                        "@packages.example/private.tgz"
                    )
                }
            }
        ),
        encoding="utf-8",
    )

    result = detect_dependencies(tmp_path)

    serialized = json.dumps(result)
    assert "ghp_abcdefghijklmnopqrstuvwxyz1234" not in serialized
    assert "[REDACTED]" in serialized


def test_dependency_detector_skips_symlinked_manifest(tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside.json"
    outside.write_text('{"dependencies":{"leak":"1.0"}}', encoding="utf-8")
    link = tmp_path / "package.json"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Creating symlinks is not permitted in this environment")

    assert detect_dependencies(tmp_path)["manifests"] == []


def test_detects_python_project_tool_dependency_sections(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        """
[tool.poetry.dependencies]
python = "^3.11"
fastapi = "^0.115"

[tool.poetry.group.test.dependencies]
pytest = "^8"

[tool.pdm.dependencies]
httpx = ">=0.27"

[tool.pdm.dev-dependencies.test]
coverage = ">=7"
""",
        encoding="utf-8",
    )

    result = detect_dependencies(tmp_path)

    assert {item["name"] for item in result["dependencies"]} == {
        "fastapi",
        "httpx",
        "coverage",
        "pytest",
    }


def test_detects_composer_gem_maven_and_gradle_manifests(tmp_path):
    (tmp_path / "composer.json").write_text(
        '{"require":{"php":"^8.2","laravel/framework":"^11.0"}}',
        encoding="utf-8",
    )
    (tmp_path / "Gemfile").write_text(
        "source 'https://rubygems.org'\ngem 'rails', '~> 7.1'\n",
        encoding="utf-8",
    )
    (tmp_path / "pom.xml").write_text(
        "<project><dependencies><dependency>"
        "<groupId>org.springframework.boot</groupId>"
        "<artifactId>spring-boot-starter-web</artifactId>"
        "<version>3.3.0</version>"
        "</dependency></dependencies></project>",
        encoding="utf-8",
    )
    (tmp_path / "build.gradle.kts").write_text(
        'dependencies { implementation("org.example:library:1.2.3") }\n',
        encoding="utf-8",
    )

    result = detect_dependencies(tmp_path)

    framework_names = {item["name"] for item in result["frameworks"]}
    assert {"Laravel", "Ruby on Rails", "Spring Boot"} <= framework_names
    assert result["total_dependencies"] == 4
    assert {item["file"] for item in result["manifests"]} == {
        "composer.json",
        "Gemfile",
        "pom.xml",
        "build.gradle.kts",
    }

def test_requirement_comments_and_hashes_are_not_part_of_the_version(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "fastapi==1.0 # web\nhttpx==2.0 \\\n    --hash=sha256:abc\n"
        "rich>=13 ; python_version > '3.8'\n",
        encoding="utf-8",
    )

    result = detect_dependencies(tmp_path)

    assert [(d["name"], d["version"]) for d in result["dependencies"]] == [
        ("fastapi", "==1.0"),
        ("httpx", "==2.0"),
        ("rich", ">=13 ; python_version > '3.8'"),
    ]

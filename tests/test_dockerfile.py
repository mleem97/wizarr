import re
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[1] / "Dockerfile"


def test_dockerfile_sets_default_bind_port_for_runtime_and_healthcheck():
    dockerfile = DOCKERFILE.read_text()

    assert "ENV HOST=0.0.0.0" in dockerfile
    assert "ENV PORT=5690" in dockerfile
    assert "http://localhost:${PORT:-5690}/health" in dockerfile


def test_runtime_image_declares_its_own_oci_labels():
    # The runtime stage is FROM the uv image, whose OCI labels describe uv.
    # Labels are inherited, so the runtime stage must set all of them itself.
    instructions = re.sub(r"\\\n\s*", " ", DOCKERFILE.read_text())
    runtime_stage = instructions.rsplit("FROM ghcr.io/astral-sh/uv:", 1)[-1]

    label = re.search(r"^LABEL (.*)$", runtime_stage, re.MULTILINE)
    assert label, "runtime stage must set OCI labels"
    for key in (
        "org.opencontainers.image.title",
        "org.opencontainers.image.description",
        "org.opencontainers.image.url",
        "org.opencontainers.image.source",
        "org.opencontainers.image.licenses",
        "org.opencontainers.image.version",
        "org.opencontainers.image.revision",
        "org.opencontainers.image.created",
    ):
        assert key + "=" in label.group(1), key


def test_runtime_image_does_not_ship_node_modules():
    # Join the continuation lines, so that each instruction is on one line.
    instructions = re.sub(r"\\\n\s*", " ", DOCKERFILE.read_text())
    dockerignore = (DOCKERFILE.parent / ".dockerignore").read_text().splitlines()

    # The RUN instruction that builds the assets also removes node_modules ...
    assert re.search(
        r"^RUN .*npm --prefix app/static/? run build\b.*"
        r"&&\s*rm -rf app/static/node_modules\b",
        instructions,
        re.MULTILINE,
    )
    # ... and the build context never contains a local node_modules.
    assert "**/node_modules" in dockerignore


def test_runtime_image_does_not_ship_static_build_inputs():
    # Flask serves everything under app/static/. The build inputs are not
    # needed at run time, and package-lock.json lists exact versions.
    instructions = re.sub(r"\\\n\s*", " ", DOCKERFILE.read_text())
    build = re.search(
        r"^RUN .*npm --prefix app/static/? run build\b.*$", instructions, re.MULTILINE
    )
    assert build

    for path in (
        "app/static/package.json",
        "app/static/package-lock.json",
        "app/static/copy-assets.js",
        "app/static/watch-tailwind.sh",
        "app/static/src",
    ):
        assert re.search(
            r"rm -rf [^&]*" + re.escape(path) + r"(\s|$)", build.group(0)
        ), path

import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

import jsii
from aws_cdk import (
    AssetHashType,
    BundlingOptions,
    ILocalBundling,
)
from aws_cdk import (
    aws_lambda as lambda_,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"
LAMBDA_MAX_UNZIPPED_BYTES = 250 * 1024 * 1024


@jsii.implements(ILocalBundling)
class UvBundling:
    """Builds the Lambda zip contents locally with `uv` (no Docker needed).

    Installs the locked runtime dependencies for Lambda's platform
    (Linux x86_64, Python 3.13) and copies the `src/*.py` modules next to them.
    """

    def try_bundle(self, output_dir: str, options: BundlingOptions) -> bool:
        with tempfile.TemporaryDirectory() as tmp:
            requirements = Path(tmp) / "requirements.txt"
            subprocess.run(
                [
                    "uv", "export", "--frozen", "--no-dev", "--no-default-groups",
                    "--no-emit-project",
                    "--output-file", str(requirements),
                ],
                cwd=REPO_ROOT,
                check=True,
            )  # fmt: skip
            subprocess.run(
                [
                    "uv", "pip", "install", "--requirement", str(requirements),
                    # Exactly the files in uv.lock, and no package build scripts.
                    "--require-hashes", "--only-binary", ":all:",
                    "--target", output_dir,
                    "--python-platform", "x86_64-manylinux2014",
                    "--python-version", "3.13",
                ],
                check=True,
            )  # fmt: skip
        for module in SRC.glob("*.py"):
            shutil.copy(module, output_dir)
        size = sum(f.stat().st_size for f in Path(output_dir).rglob("*") if f.is_file())
        if size > LAMBDA_MAX_UNZIPPED_BYTES:
            raise RuntimeError(
                f"Lambda bundle is {size / 1e6:.0f} MB unzipped (limit 250 MB): "
                "check that only runtime dependencies are exported"
            )
        return True


def _source_hash() -> str:
    """Hash of the code, lockfile and bundling recipe, so the asset changes with any."""
    digest = hashlib.sha256()
    for path in [*sorted(SRC.glob("*.py")), REPO_ROOT / "uv.lock", Path(__file__)]:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def bundled_code() -> lambda_.Code:
    """Lambda code built from `src/` and the locked dependencies."""
    return lambda_.Code.from_asset(
        str(SRC),
        asset_hash_type=AssetHashType.CUSTOM,
        asset_hash=_source_hash(),
        bundling=BundlingOptions(
            # Only used if local bundling fails; the command mirrors UvBundling.
            image=lambda_.Runtime.PYTHON_3_13.bundling_image,
            command=[
                "bash",
                "-c",
                "echo 'local bundling with uv is required' >&2; exit 1",
            ],
            local=UvBundling(),  # pyright: ignore[reportArgumentType]
        ),
    )

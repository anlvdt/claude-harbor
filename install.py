#!/usr/bin/env python3
"""Build and install Claude Harbor. Profile/login data is installed at first launch."""
import shutil
import tempfile
from pathlib import Path
from build import build
from verify_release import verify_release


def main():
    app = build()
    destination = Path.home() / 'Applications' / app.name
    backup = destination.with_name('Claude Harbor.previous.app')
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Stage on the destination filesystem so publication uses a rename.
    staging = Path(tempfile.mkdtemp(prefix='.harbor-install-', dir=destination.parent))
    candidate = staging / app.name
    previous = staging / backup.name
    moved_backup = moved_destination = False
    cleanup = True
    try:
        shutil.copytree(app, candidate, symlinks=True)
        verify_release(candidate)
        try:
            if destination.exists():
                if backup.exists():
                    backup.rename(previous)
                    moved_backup = True
                destination.rename(backup)
                moved_destination = True
            candidate.rename(destination)
        except BaseException:
            try:
                if moved_destination:
                    backup.rename(destination)
                if moved_backup:
                    previous.rename(backup)
            except BaseException as error:
                # Never delete recovery bundles if the filesystem also rejects rollback.
                cleanup = False
                raise RuntimeError(
                    f'Install rollback failed; recovery bundles retained at {backup} and {staging}'
                ) from error
            raise
    finally:
        if cleanup:
            shutil.rmtree(staging)
    print(destination)


if __name__ == '__main__':
    main()

"""Skills shipped with the stellariso package.

Run ``python -m stellariso.skills`` to print the skills directory's
location and the deployment guide pointer.
"""

from pathlib import Path

root = Path(__file__).parent.resolve()

__all__ = ["root"]

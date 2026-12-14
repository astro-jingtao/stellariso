"""Print the deployed skills root (python -m stellariso.skills)."""

from stellariso.skills import root

print(root)
print(f"Deployment guide: {root / 'SKILL-DEPLOY.md'}")

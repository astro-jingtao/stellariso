"""Warning categories for stellariso.

Warnings (unlike exceptions) cover situations where execution continues but
the result differs from what was literally asked for. Every warning category
here corresponds to a condition that is also recorded in provenance or in
selection metadata attached to the returned objects.
"""

__all__ = [
    "CatalogChecksumMismatchWarning",
    "CatalogSizeMismatchWarning",
    "ChecksumUnavailableWarning",
    "CmdFormDriftWarning",
    "CmdFormOptionWarning",
    "DeprecatedReleaseWarning",
    "DerivedQuantityWarning",
    "IncompleteMetadataWarning",
    "NearestGridPointWarning",
    "PhaseMappingWarning",
    "SourceFallbackWarning",
    "StellarIsoWarning",
    "ThirdPartySourceWarning",
]


class StellarIsoWarning(UserWarning):
    """Base class for all stellariso warnings."""


class NearestGridPointWarning(StellarIsoWarning):
    """A nearest grid point was returned instead of the requested exact one."""


class DerivedQuantityWarning(StellarIsoWarning):
    """A quantity was derived from other quantities rather than read natively."""


class IncompleteMetadataWarning(StellarIsoWarning):
    """Metadata expected from the upstream product is missing or partial."""


class DeprecatedReleaseWarning(StellarIsoWarning):
    """The selected release is deprecated upstream."""


class PhaseMappingWarning(StellarIsoWarning):
    """A native phase code has no confident mapping to the coarse unified
    phase scheme, or a mapping crosses phase boundaries."""


class ThirdPartySourceWarning(StellarIsoWarning):
    """An asset was (or would be) obtained from a non-official source."""


class SourceFallbackWarning(StellarIsoWarning):
    """A catalog file was fetched from a source other than the release
    catalog's default one because the default (and possibly further
    sources ahead in the order) failed; the URL actually used is
    recorded with the file."""


class ChecksumUnavailableWarning(StellarIsoWarning):
    """No checksum is available to verify an asset's integrity."""


class CatalogSizeMismatchWarning(StellarIsoWarning):
    """A downloaded archive's size differs from the size recorded in the
    release catalog at verification time (the upstream file may have been
    replaced)."""


class CatalogChecksumMismatchWarning(StellarIsoWarning):
    """A downloaded archive hashes to a different checksum than the one
    recorded in the release catalog at verification time (the upstream
    file may have been replaced); the download's own recorded sha256
    remains the integrity anchor."""


class CmdFormDriftWarning(StellarIsoWarning):
    """The live CMD web form declares fields the submitted payload does not
    send; if any of them is required upstream, the job will come back as a
    header-only table (which fetch_output refuses loudly)."""


class CmdFormOptionWarning(StellarIsoWarning):
    """A CMD form option combination that upstream documents as accepted
    but ineffective (or outside the well-tested range); the job will run
    without applying what the option suggests."""

"""File handling shared by the three model readers: a file a reader opens
is closed again, a stream handed in is left to the caller."""

from __future__ import annotations

import gc
import gzip
from pathlib import Path
import warnings

import pytest

from stellariso.models.mist.reader import parse_mist_iso
from stellariso.models.padova.reader import parse_padova1994, parse_padova2000
from stellariso.models.parsec.reader import parse_parsec_cmd

DATA = Path(__file__).parent / "data"
READERS = [
    (parse_padova1994, DATA / "padova" / "p1994" / "table5", "ascii"),
    (parse_padova2000, DATA / "padova" / "p2000" / "isochron.dat", "ascii"),
    (parse_mist_iso, DATA / "mist" / "MIST_v1.2_feh_m1.00_afe_p0.0_vvcrit0.4_fixture.iso", "ascii"),
    (parse_parsec_cmd, DATA / "parsec" / "cmd_form" / "output_table.dat", "utf-8"),
]
IDS = ["padova1994", "padova2000", "mist", "parsec"]


def _resource_warnings(parse, source) -> list[str]:
    """What parsing ``source`` left to the garbage collector, as warnings."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        parse(source)
        gc.collect()  # an unclosed file warns when it is collected
    return [str(w.message) for w in caught if issubclass(w.category, ResourceWarning)]


class TestFiles:
    @pytest.mark.parametrize(("parse", "path", "encoding"), READERS, ids=IDS)
    def test_a_plain_file_the_reader_opens_is_closed(self, parse, path, encoding):
        assert _resource_warnings(parse, path) == []

    @pytest.mark.parametrize(("parse", "path", "encoding"), READERS, ids=IDS)
    def test_a_gzip_file_the_reader_opens_is_closed(self, parse, path, encoding, tmp_path):
        archived = tmp_path / (path.name + ".gz")
        with gzip.open(archived, "wb") as fh:
            fh.write(path.read_bytes())
        assert _resource_warnings(parse, archived) == []

    @pytest.mark.parametrize(("parse", "path", "encoding"), READERS, ids=IDS)
    def test_a_stream_handed_in_is_left_to_the_caller(self, parse, path, encoding):
        """A stream the caller opened is the caller's to close: the reader
        neither closes it nor is blamed for it."""
        with open(path, encoding=encoding) as stream:
            parse(stream)
            assert not stream.closed

import os
import shutil
import sys
import tempfile
import unittest
from os.path import dirname, join

import numpy as np
import pytest
import responses

from sardem import cli, dem, download, utils


DATA_PATH = join(dirname(__file__), "data")
NETRC_PATH = join(DATA_PATH, "netrc")


class TestNetrc(unittest.TestCase):
    def test_format(self):
        n = download.Netrc(NETRC_PATH)
        expected = (
            "machine urs.earthdata.nasa.gov\n\tlogin testuser\n\tpassword testpass\n"
        )

        self.assertEqual(n.format(), expected)


class TestTile(unittest.TestCase):
    def setUp(self):
        self.bounds = utils.bounding_box(-155.4, 19.75, 0.001, 0.001)

    def test_init(self):
        t = download.Tile(*self.bounds)
        expected = (-155.4, 19.749, -155.399, 19.75)

        self.assertEqual(expected, t.bounds)


class TestDownload(unittest.TestCase):
    def setUp(self):
        self.bounds = utils.bounding_box(-155.4, 19.75, 0.001, 0.001)
        self.test_tile = "N19W156"
        self.hgt_url = (
            "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/"
            "SRTMGL1.003/N19W156.SRTMGL1.hgt/N19W156.SRTMGL1.hgt.zip"
        )

        sample_hgt_path = join(DATA_PATH, self.test_tile + ".hgt.zip")
        with open(sample_hgt_path, "rb") as f:
            self.sample_hgt_zip = f.read()

        self.cache_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.cache_dir)

    def test_init(self):
        d = download.Downloader([self.test_tile], netrc_file=NETRC_PATH)
        self.assertEqual(
            d.data_url,
            "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/SRTMGL1.003",
        )

    @responses.activate
    def test_download(self):
        responses.add(responses.GET, self.hgt_url, body=self.sample_hgt_zip, status=200)
        d = download.Downloader(
            [self.test_tile], netrc_file=NETRC_PATH, cache_dir=self.cache_dir
        )
        d.download_all()
        self.assertTrue(os.path.exists(d._filepath(self.test_tile)))

    @responses.activate
    def test_all_tiles_missing_raises_and_leaves_no_zero_tiles(self):
        # A source that returns 404 for every tile must not give an all-zero DEM,
        # and must not leave zero tiles in the cache to be reused later.
        responses.add(responses.GET, self.hgt_url, status=404)
        d = download.Downloader(
            [self.test_tile], netrc_file=NETRC_PATH, cache_dir=self.cache_dir
        )
        with self.assertRaises(ValueError):
            d.download_all()
        self.assertFalse(os.path.exists(d._filepath(self.test_tile)))

    @responses.activate
    def test_some_tiles_missing_are_zero_filled(self):
        # Open-ocean tiles do not exist: a 404 for some tiles is still zero-filled.
        ocean = "N19W157"
        ocean_url = self.hgt_url.replace(self.test_tile, ocean)
        responses.add(responses.GET, self.hgt_url, body=self.sample_hgt_zip, status=200)
        responses.add(responses.GET, ocean_url, status=404)
        d = download.Downloader(
            [self.test_tile, ocean], netrc_file=NETRC_PATH, cache_dir=self.cache_dir
        )
        d.download_all()
        zeros = np.fromfile(d._filepath(ocean), dtype=np.int16)
        self.assertEqual(zeros.size, 3601 * 3601)
        self.assertFalse(zeros.any())


class TestBounds:
    coords = [
        [-156.0, 18.7],
        [-154.6, 18.7],
        [-154.6, 20.3],
        [-156.0, 20.3],
        [-156.0, 18.7],
    ]
    left_lon = -156.0
    top_lat = 20.3
    dlat = 1.6
    dlon = 1.4

    def test_corner_input(self):
        result = utils.corner_coords(self.left_lon, self.top_lat, self.dlon, self.dlat)
        assert set(tuple(c) for c in result) == set(tuple(c) for c in self.coords)

    def test_bounding_box(self):
        assert utils.bounding_box(
            self.left_lon, self.top_lat, self.dlon, self.dlat
        ) == ((-156.0, 18.7, -154.6, 20.3))


def test_main_srtm(tmp_path, srtm_tile_path, srtm_tile, srtm_tile_bbox):
    tmp_output = tmp_path / "output.dem"
    dem.main(
        output_name=str(tmp_output),
        bbox=srtm_tile_bbox,
        keep_egm=True,
        data_source="NASA",
        output_type="int16",
        output_format="ENVI",
        cache_dir=str(srtm_tile_path.parent),
    )
    output = np.fromfile(tmp_output, dtype=np.int16).reshape(3600, 3600)
    np.testing.assert_allclose(srtm_tile[:-1, :-1], output, atol=1)


def test_main_srtm_writes_int16_by_default(
    tmp_path, srtm_tile_path, srtm_tile, srtm_tile_bbox
):
    # GDAL reads a raw .dem as int16, so the float32 default must not reach the file
    tmp_output = tmp_path / "output.dem"
    dem.main(
        output_name=str(tmp_output),
        bbox=srtm_tile_bbox,
        keep_egm=True,
        data_source="NASA",
        cache_dir=str(srtm_tile_path.parent),
    )
    assert tmp_output.stat().st_size == 3600 * 3600 * 2
    output = np.fromfile(tmp_output, dtype=np.int16).reshape(3600, 3600)
    np.testing.assert_allclose(srtm_tile[:-1, :-1], output, atol=1)


def test_main_srtm_ellipsoidal_heights_need_a_dem_name(
    tmp_path, srtm_tile_path, srtm_tile_bbox
):
    tmp_output = tmp_path / "output.tif"
    with pytest.raises(ValueError, match="ends in .dem"):
        dem.main(
            output_name=str(tmp_output),
            bbox=srtm_tile_bbox,
            keep_egm=False,
            data_source="NASA",
            cache_dir=str(srtm_tile_path.parent),
        )
    assert not tmp_output.exists()


def test_cli_names_the_nasa_output_dem(monkeypatch):
    called = {}
    monkeypatch.setattr(dem, "main", lambda **kwargs: called.update(kwargs))
    monkeypatch.setattr(
        sys,
        "argv",
        ["sardem", "--bbox", "-156", "19", "-155", "20", "--data-source", "NASA"],
    )
    cli.cli()
    assert called["output_name"] == "elevation.dem"
    assert called["output_format"] == "ENVI"


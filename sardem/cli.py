"""
Command line interface for running sardem
"""

import json
from argparse import (
    ArgumentError,
    ArgumentParser,
    ArgumentTypeError,
    FileType,
    RawTextHelpFormatter,
)

from sardem.download import Downloader
from sardem import utils


def positive_small_int(argstring):
    try:
        intval = int(argstring)
        assert 0 < intval < 50
    except (ValueError, AssertionError):
        raise ArgumentTypeError("--rate must be positive integer < 50")
    return intval


DESCRIPTION = """Download and stitch DEM data for local InSAR processing.

    Pick a lat/lon bounding box for a DEM, and it will download
    the necessary SRTM1 tiles, stitch together, then upsample.

    The `--bbox` convention points to the *edges* of the [left, bottom, right, top]
    pixels, following the "pixel is area" convention as used in gdal.
    I.e. (left, bottom) refers to the lower left corner of the lower left pixel.

    Usage Examples:
        sardem --bbox -156 18.8 -154.7 20.3  # bounding box: [left  bottom  right top]
        sardem -156.0 20.2 1 2 --xrate 2 --yrate 2  # Makes a box 1 degree wide, 2 deg high
        sardem --bbox -156 18.8 -154.7 20.3 --data-source COP  # Copernicus DEM
        sardem --geojson dem_area.geojson -x 11 -y 3 # Use geojson file to define area
        sardem --bbox -156 18.8 -154.7 20.3 --data-source NASA_WATER -o my_watermask.wbd # Water mask
        sardem --bbox -156 18.8 -154.7 20.3 --data COP -isce  # Generate .isce XML files as well
        sardem --bbox -104 30 -103 31 --data-source 3DEP  # USGS 3DEP lidar DEM (US only)
        sardem --bbox -118.4 33.7 -118.3 33.8 --data-source 3DEP_1M  # USGS 3DEP 1m lidar (US only)
        sardem --bbox -104 30 -103 31 --data-source NISAR  # NISAR DEM (requires Earthdata login)


    Default out is elevation.tif for GTiff format (the default).
    If making the binary ROI_PAC format, will also creates elevation.tif.rsc with 
    start lat/lon, stride, and other info."""


def get_cli_args():
    parser = ArgumentParser(
        prog="sardem",
        description=DESCRIPTION,
        formatter_class=RawTextHelpFormatter,
    )
    parser.add_argument(
        "left_lon",
        nargs="?",
        type=float,
        help="Left (western) most longitude of DEM box (degrees, west=negative)",
    )
    parser.add_argument(
        "top_lat",
        nargs="?",
        type=float,
        help="Top (northern) most latitude of DEM box (degrees)",
    )
    parser.add_argument(
        "dlon", nargs="?", type=float, help="Width of DEM box (degrees)"
    )
    parser.add_argument(
        "dlat", nargs="?", type=float, help="Height of DEM box (degrees)"
    )
    parser.add_argument(
        "--bbox",
        nargs=4,
        metavar=("left", "bottom", "right", "top"),
        type=float,
        help="Bounding box of area of interest "
        " (e.g. --bbox -106.1 30.1 -103.1 33.1 ). \n"
        "--bbox points to the *edges* of the pixels, \n"
        " following the 'pixel is area' convention as used in gdal. ",
    )
    parser.add_argument(
        "--geojson",
        "-g",
        type=FileType(),
        help="Alternate to corner/dlon/dlat box specification: \n"
        "File containing the geojson object for DEM bounds",
    )
    parser.add_argument(
        "--wkt-file",
        type=FileType(),
        help="Alternate to corner/dlon/dlat box specification: \n"
        "File containing the WKT string for DEM bounds",
    )
    parser.add_argument(
        "--xrate",
        "-x",
        default=1,
        type=positive_small_int,
        help="Rate in x dir to upsample DEM (default=1, no upsampling)",
    )
    parser.add_argument(
        "--yrate",
        "-y",
        default=1,
        type=positive_small_int,
        help="Rate in y dir to upsample DEM (default=1, no upsampling)",
    )
    parser.add_argument(
        "--output",
        "-o",
        help="Name of output dem file"
        " (default=elevation.tif for GTiff, elevation.dem otherwise, watermask.flg for water mask)",
    )
    parser.add_argument(
        "--data-source",
        "-d",
        choices=Downloader.VALID_SOURCES,
        type=str.upper,
        default="COP",
        help="Source of DEM data (default %(default)s). See README for more.",
    )
    parser.add_argument(
        "-isce",
        "--make-isce-xml",
        action="store_true",
        help="Make an isce2 XML file for the DEM.",
    )
    parser.add_argument(
        "--keep-egm",
        action="store_true",
        help=(
            "Keep the DEM heights as geoid heights above EGM96 or EGM2008. "
            "Default is to convert to WGS84 for InSAR processing."
        ),
    )
    parser.add_argument(
        "--shift-rsc",
        action="store_true",
        help=(
            "Shift the .rsc file by half a pixel so that X_FIRST and Y_FIRST "
            "are at the pixel center (instead of GDAL's convention of the top left edge)."
            " Default is GDAL's top-left edge convention."
        ),
    )
    parser.add_argument(
        "--cache-dir",
        help=(
            "Location to save downloaded files (Default = {})".format(
                utils.get_cache_dir()
            )
        ),
    )
    parser.add_argument(
        "--output-format",
        "-of",
        choices=["ENVI", "GTiff", "ROI_PAC"],
        default="GTiff",
        help="Output format (default %(default)s). Used for COP/NISAR data; NASA data always outputs ENVI format.",
    )
    parser.add_argument(
        "--output-type",
        "-ot",
        choices=["int16", "float32", "uint8"],
        type=str.lower,
        default="float32",
        help="Output data type (default %(default)s). NASA data is always int16.",
    )
    parser.add_argument(
        "--vrt-filename",
        help=(
            "Path or URL to a VRT to read tiles from (COP and NISAR sources only).\n"
            "Useful when the default remote VRT is slow or unreachable: download\n"
            "the VRT tree locally with `--download-cop-vrt DEST` and pass\n"
            "DEST/cop_global.vrt here."
        ),
    )
    parser.add_argument(
        "--download-cop-vrt",
        metavar="DEST",
        help=(
            "Download the COP DEM VRT tree from GitHub into DEST and exit.\n"
            "After downloading, pass DEST/cop_global.vrt to --vrt-filename on\n"
            "subsequent runs to avoid the slow remote VRT resolution path."
        ),
    )
    return parser.parse_args()


def cli():
    args = get_cli_args()
    import sardem.dem

    if args.download_cop_vrt:
        from sardem import cop_dem

        path = cop_dem.download_local_vrt(args.download_cop_vrt)
        print("Wrote local COP VRT tree. Use:")
        print("    sardem ... --vrt-filename {}".format(path))
        return

    if (args.left_lon and args.geojson) or (args.left_lon and args.bbox):
        raise ArgumentError(
            args.geojson,
            "Can only use one type of bounding box specifier: (left_lon top_lat dlon dlat) "
            ", --geojson, --bbox, or --wkt-file",
        )
    # Need all 4 positionals, or the --geojson
    elif (
        any(a is None for a in (args.left_lon, args.top_lat, args.dlon, args.dlat))
        and not args.geojson
        and not args.bbox
        and not args.wkt_file
    ):
        raise ValueError("Need --bbox, --geojson, or --wkt-file")

    geojson_dict = json.load(args.geojson) if args.geojson else None
    if args.left_lon:
        left_lon, top_lat = args.left_lon, args.top_lat
        dlon, dlat = args.dlon, args.dlat
        bbox = utils.bounding_box(left_lon, top_lat, dlon, dlat)
    elif args.bbox:
        bbox = args.bbox
    else:
        bbox = None

    # The NASA sources write a raw file with a .rsc sidecar, never a GeoTIFF
    if args.data_source in ("NASA", "NASA_WATER"):
        args.output_format = "ENVI"

    if not args.output:
        if args.data_source == "NASA_WATER":
            output = "watermask.flg"
        elif args.output_format == "GTiff":
            output = "elevation.tif"
        else:
            output = "elevation.dem"
    else:
        output = args.output

    # Force the water mask to be uint8
    if args.data_source == "NASA_WATER":
        args.output_type = "uint8"

    sardem.dem.main(
        output_name=output,
        bbox=bbox,
        geojson=geojson_dict,
        wkt_file=args.wkt_file,
        data_source=args.data_source,
        xrate=args.xrate,
        yrate=args.yrate,
        make_isce_xml=args.make_isce_xml,
        keep_egm=args.keep_egm,
        shift_rsc=args.shift_rsc,
        cache_dir=args.cache_dir,
        output_format=args.output_format,
        output_type=args.output_type,
        vrt_filename=args.vrt_filename,
    )

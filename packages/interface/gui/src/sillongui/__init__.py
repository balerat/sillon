"""sillongui: a read-only desktop browser for sillon projects."""

import os

# The daemon appends to a run's HDF5 glob while the run is live, and again
# whenever an analysis is logged. A reader holding HDF5's default file lock
# makes those writes fail, and the GUI must never get in the daemon's way.
# Set process-wide, so silloncore's readers (which open with the default) and
# the Data tab agree: HDF5 refuses two opens of one file with different
# locking flags. It only takes effect if set before h5py loads the library,
# which importing this package first (as `sillon-gui` does) guarantees.
os.environ["HDF5_USE_FILE_LOCKING"] = "FALSE"

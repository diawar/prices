import os
import runpy
import sys


if os.name == 'nt' and not hasattr(os, 'fchmod'):
    # Temporary export files inherit the output folder's Windows security.
    os.fchmod = lambda fd, mode: None

sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')

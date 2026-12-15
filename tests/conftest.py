import os
import sys

# Make the app modules importable no matter which folder pytest is started from.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

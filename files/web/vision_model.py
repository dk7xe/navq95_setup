"""Model of vision_node (navq95_vision) for its next start.

The choice is the "model:" line of ~/.config/navq95/vision.yaml; every other line
stays as it is. Only model files that are on the board can be chosen.
"""
import glob
import os
import re

CONFIG = '~/.config/navq95/vision.yaml'
# The output format that vision_node can decode ("-smart" YOLOv8 for the i.MX 95).
PATTERN = 'yolov8*-det-*-smart.imx95.tflite'
SIZES = 'nsmlx'
LINE = re.compile(r'^([ \t]*model:[ \t]*)(["\']?)([^"\'#\n]+?)\2([ \t]*(?:#.*)?)$', re.MULTILINE)


def _find(text):
    found = LINE.search(text)
    if not found:
        raise ValueError('no "model:" line in vision.yaml')
    return found


def _order(name):
    size = name[6:7]
    return (SIZES.index(size) if size and size in SIZES else len(SIZES), name)


def _available(folder):
    paths = glob.glob(os.path.join(glob.escape(folder), PATTERN))
    return sorted((os.path.basename(p) for p in paths if os.path.isfile(p)), key=_order)


def load(path=CONFIG):
    """Return the configured model file name and the names that can be chosen."""
    with open(os.path.expanduser(path)) as f:
        current = _find(f.read()).group(3)
    return {'configured': os.path.basename(current),
            'models': _available(os.path.dirname(current))}


def save(name, path=CONFIG):
    """Write the model with this file name into the configuration."""
    path = os.path.realpath(os.path.expanduser(path))
    with open(path, newline='') as f:
        text = f.read()
    found = _find(text)
    folder = os.path.dirname(found.group(3))
    if name not in _available(folder):
        raise ValueError('this model is not on the board')
    text = text[:found.start(3)] + os.path.join(folder, name) + text[found.end(3):]
    temp = path + '.tmp'
    with open(temp, 'w', newline='') as f:
        f.write(text)
    os.chmod(temp, os.stat(path).st_mode & 0o777)
    os.replace(temp, path)

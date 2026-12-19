"""Run from web with Python, NumPy, SciPy and Pillow. No downloads."""
from pathlib import Path
import hashlib
import json
import re
import struct
import numpy as np
from PIL import Image
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

root = Path('public/assets/vector-2.3a')
manifest = Path('../docs/assets/vector-2.3a-manifest.md').read_text()
hashes = re.findall(r'\[([\w.-]+)\].*?`([a-f0-9]{64})`', manifest)
assert len(hashes) == 9
for name, digest in hashes:
    assert hashlib.sha256((root/name).read_bytes()).hexdigest() == digest, name
    print(name, 'SHA-256 OK')

for name, size in {'windpack.jpg': (1536, 1536), 'strata-cell.jpg': (3072, 1024),
                   'spruce-atlas.png': (1024, 512)}.items():
    with Image.open(root/name) as image:
        image.load()
        assert image.size == size
        if name.endswith('png'):
            assert image.mode == 'RGBA'


def components(name):
    raw = (root/(name+'.glb')).read_bytes()
    magic, version, size, n = struct.unpack_from('<4sIII', raw)
    assert (magic, version, size) == (b'glTF', 2, len(raw))
    doc = json.loads(raw[20:20+n])
    node, = doc['nodes']
    assert not {'matrix', 'rotation', 'scale', 'translation'} & node.keys()
    assert node['mesh'] == 0

    def array(index):
        spec = doc['accessors'][index]
        view = doc['bufferViews'][spec['bufferView']]
        width = {'VEC3': 3, 'SCALAR': 1}[spec['type']]
        dtype = np.dtype({5123: '<u2', 5125: '<u4', 5126: '<f4'}[spec['componentType']])
        offset = 28+n+spec.get('byteOffset', 0)+view.get('byteOffset', 0)
        return np.ndarray((spec['count'], width), dtype, raw, offset,
                          strides=(view.get('byteStride', width*dtype.itemsize), dtype.itemsize))

    for primitive in doc['meshes'][0]['primitives']:
        # Weld split normals at the same location, then follow triangle edges.
        xyz = array(primitive['attributes']['POSITION'])
        assert np.isfinite(xyz).all()
        points, inverse = np.unique(xyz.round(5), axis=0, return_inverse=True)
        faces = inverse.ravel()[array(primitive['indices']).ravel()].reshape(-1, 3)
        edges = coo_matrix((np.ones(faces.size), (faces.ravel(), np.roll(faces, 1, axis=1).ravel())),
                           shape=(len(points), len(points)))
        count, labels = connected_components(edges, directed=False)
        for j in range(count):
            part = points[labels == j]
            yield np.r_[part.min(0), part.max(0)]


# Local component bounds in metres. These are visual features, not certified nozzles.
features = {
    'well-a': [[-.21,-7.43,-.21,.21,1.07,.21],[-.3256,-2.3748,-.3256,.3256,-2.311,.3256]],
    'lp-01': [[1.31,-.32,-.16,1.93,0,.16],[.75,.26,-.17,1.09,.68,.17],
              [-2.935,1.02,-1.025,2.935,1.18,1.025]],
    'trap-a': [[-.118,-.615,-.118,.118,.035,.118]],
    'blower': [[-1.93,.88,-.17,-.61,1.22,.17]],
    'ls-01': [[1.97,-1.12,-.925,2.15,1.12,.925],[-2.15,-1.12,-.925,-1.97,1.12,.925]],
    'lt-01': [[-1.68,.22,-1.68,1.68,4.29,1.68]]
}
for name, expected in features.items():
    parts = np.array(list(components(name)))
    extent = parts[:, 3:].max(0)-parts[:, :3].min(0)
    row = next(line for line in manifest.splitlines() if name+'.glb]' in line)
    dims = list(map(float, row.split('|')[3].split('×')))
    assert np.allclose(extent, dims, atol=.00051), (name, extent)
    for feature in expected:
        assert np.any(np.max(np.abs(parts-feature), axis=1) < .0001), (name, feature)
    print(name, 'identity pivot, XYZ', extent, 'matched', len(expected), 'features')

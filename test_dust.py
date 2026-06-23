import trimesh
import numpy as np

def memory_efficient_dust_removal(mesh, dust_fraction=0.002):
    # Get connected components of faces
    components = trimesh.graph.connected_components(
        edges=mesh.face_adjacency,
        nodes=np.arange(len(mesh.faces))
    )
    if len(components) > 1:
        biggest_len = max(len(c) for c in components)
        min_faces = max(biggest_len * dust_fraction, 8)
        
        # Gather all face indices that we want to keep
        keep_faces = []
        for c in components:
            if len(c) >= min_faces:
                keep_faces.append(c)
        
        keep_faces = np.concatenate(keep_faces)
        
        # Submesh efficiently by just updating the faces
        # trimesh.update_faces is not a method, we need to mask
        mask = np.zeros(len(mesh.faces), dtype=bool)
        mask[keep_faces] = True
        mesh.update_faces(mask)
        mesh.remove_unreferenced_vertices()
    return mesh

# Test with a dummy mesh
mesh = trimesh.creation.icosphere(subdivisions=2)
print("Before:", len(mesh.faces))
mesh = memory_efficient_dust_removal(mesh)
print("After:", len(mesh.faces))

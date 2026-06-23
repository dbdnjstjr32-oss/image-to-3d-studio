import sys
import os

repo_dir = r"C:\Users\dbdnj\Desktop\이미지  투3d\third_party\TripoSG"
sys.path.insert(0, repo_dir)

from triposg.pipelines.pipeline_triposg import TripoSGPipeline

# Test 1: Passing Repo ID (like our adapter does)
print("Test 1: Repo ID")
try:
    pipe1 = TripoSGPipeline.from_pretrained('VAST-AI/TripoSG')
    print("Success Repo ID")
except Exception as e:
    print(f"Failed Repo ID: {e}")

# Test 2: Passing Local Directory (like their inference.py does)
print("\nTest 2: Local Directory")
try:
    import huggingface_hub
    # Find the snapshot dir
    cache_dir = r"C:\Users\dbdnj\Desktop\이미지  투3d\data\weights\hf\hub\models--VAST-AI--TripoSG\snapshots"
    if os.path.exists(cache_dir):
        snapshots = os.listdir(cache_dir)
        if snapshots:
            local_path = os.path.join(cache_dir, snapshots[0])
            print(f"Using local path: {local_path}")
            pipe2 = TripoSGPipeline.from_pretrained(local_path)
            print("Success Local Path")
        else:
            print("No snapshots found")
    else:
        print("Cache dir not found")
except Exception as e:
    print(f"Failed Local Path: {e}")

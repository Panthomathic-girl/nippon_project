import os
import sys
import ctypes

def check_dll_load(path):
    print(f"Checking {path}...")
    if not os.path.exists(path):
        print("File does not exist.")
        return
    
    try:
        # Try to load the DLL to see the error
        lib = ctypes.WinDLL(path)
        print("Successfully loaded DLL via ctypes.")
    except Exception as e:
        print(f"Failed to load DLL via ctypes: {e}")

if __name__ == "__main__":
    pymupdf_path = os.path.join(sys.prefix, 'Lib', 'site-packages', 'pymupdf')
    extra_pyd = os.path.join(pymupdf_path, '_extra.pyd')
    
    print(f"Python Version: {sys.version}")
    print(f"Prefix: {sys.prefix}")
    
    # Try to add the pymupdf directory to the DLL search path (Python 3.8+)
    if hasattr(os, 'add_dll_directory'):
        print(f"Adding {pymupdf_path} to DLL directory...")
        os.add_dll_directory(pymupdf_path)
    
    check_dll_load(extra_pyd)
    
    try:
        print("Attempting 'import pymupdf'...")
        import pymupdf
        print("Import successful!")
    except Exception as e:
        print(f"Import failed: {e}")

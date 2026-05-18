import os, ctypes 
dll_path = os.path.abspath('dll/ftrScanAPI.dll') 
print('Chemin:', dll_path) 
print('Existe:', os.path.exists(dll_path)) 
try: 
    ctypes.windll.LoadLibrary(dll_path) 
    print('OK') 
except Exception as e: print('Erreur:', e) 

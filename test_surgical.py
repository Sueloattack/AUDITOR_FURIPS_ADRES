from services.surgical_writer import clasificar_lineas_quirurgicas

def test_import():
    print("✓ Importación de surgical_writer exitosa.")
    # Prueba básica de firma
    try:
        clasificar_lineas_quirurgicas([], "123", "456", None, "789", None)
        print("✓ Función clasificar_lineas_quirurgicas llamada sin NameError.")
    except Exception as e:
        print(f"✗ Fallo en la llamada: {e}")

if __name__ == "__main__":
    test_import()

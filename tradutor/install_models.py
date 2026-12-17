"""Pré-instala os pacotes Argos EN->PT e PT->EN (corre no build da imagem)."""
import argostranslate.package as pkg

pkg.update_package_index()
available = pkg.get_available_packages()
for from_code, to_code in (("en", "pt"), ("pt", "en")):
    match = [p for p in available
             if p.from_code == from_code and p.to_code == to_code]
    if not match:
        raise SystemExit(f"pacote Argos {from_code}->{to_code} não encontrado")
    path = match[0].download()
    pkg.install_from_path(path)
    print(f"instalado {from_code}->{to_code}")

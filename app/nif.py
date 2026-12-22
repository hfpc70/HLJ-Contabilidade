"""Validação do NIF português (dígito de controlo, módulo 11)."""

CONSUMIDOR_FINAL = "999999990"


def nif_valido(nif: str) -> bool:
    """Devolve True se o NIF tiver 9 dígitos e o dígito de controlo correto."""
    nif = (nif or "").strip()
    if len(nif) != 9 or not nif.isdigit():
        return False
    soma = sum(int(d) * (9 - i) for i, d in enumerate(nif[:8]))
    resto = soma % 11
    controlo = 0 if resto < 2 else 11 - resto
    return controlo == int(nif[8])

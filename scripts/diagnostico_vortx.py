"""Diagnóstico: por que um documento da Vórtx não entrou.

Busca o termo (DIAG_BUSCA) na API da Vórtx e mostra, para cada operação: se
ela casa com alguma empresa da cobertura (e por quê não), e as assembleias
com data e se cairiam dentro da janela de coleta.
"""
from __future__ import annotations

import os

from app.sources import vortx
from app.sources.fiduciarios import carregar_cobertura, corte


def main() -> None:
    termo = os.environ["DIAG_BUSCA"]
    cob = carregar_cobertura()
    print(f"cobertura: {len(set(cob.nome_por_chave.values()))} empresas, {len(cob.nomes)} nomes/apelidos")
    parecidos = sorted({n for n in cob.nomes if termo.lower().replace('-', '') in n.lower().replace('-', '')})
    print("nomes da cobertura com o termo:", parecidos or "nenhum")
    limite = corte()
    ops = vortx._buscar(termo)
    print(f"operações na Vórtx para {termo!r}: {len(ops)}")
    for op in ops:
        empresa = vortx._empresa_da_operacao(op, cob)
        print(f"- id={op.get('codigo')} tipo={op.get('operation_type_id')} codIf={op.get('codIf')} "
              f"emissao={op.get('emissao')} serie={op.get('serie')} cnpj={op.get('cnpj_emissora')} "
              f"apelido={op.get('apelido')!r} emissor={op.get('emissor')!r} -> cobertura={empresa!r}")
        try:
            for a in vortx.get_json(f"{vortx.API}/operacao/assembleias/por-emissor",
                                    params={"operationId": op.get("codigo")}).get("data") or []:
                quando = vortx._data(a.get("data_assembleia"), so_dia=True)
                print(f"    assembleia {a.get('data_assembleia')} {a.get('tipo_documento')} {a.get('titulo')!r} "
                      f"url={'sim' if a.get('url') else 'NAO'} na_janela={bool(quando and quando >= limite)}")
        except Exception as e:  # noqa: BLE001
            print("    erro lendo assembleias:", e)


if __name__ == "__main__":
    main()

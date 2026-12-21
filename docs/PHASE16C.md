# Fase 16C — histórico de precisão e correções

Consulta local de leitura. Manter as avaliações e o resultado em privado,
fora do repositório. O ficheiro JSON é o histórico fornecido pelo revisor.
Não há escrita na base, consultas externas, classificação política, alteração
dos alertas ou influência sobre o risco.

```sh
python -m osint_mundo.reputation data/mimir-evidence.sqlite3 \
  --reviews reviews.json --as-of 2026-12-21T12:00:00Z
```

## Registar uma avaliação

Escolher em narratives uma revisão arquivada. Verificar a alegação contra
um documento identificável, incluindo contexto, período e unidades.
Uma divergência, um preço ou uma mudança de título são insuficientes.
Usar unresolved em caso de dúvida. Exemplo fictício a adaptar com IDs reais,
fundamento, documento HTTPS e horas de avaliação com fuso.

```json
[
  {
    "claim": "Entidade X anunciou 10 unidades para dezembro de 2026",
    "revision": "ID_ORIGINAL",
    "reviewed_at": "2026-12-21T10:00:00Z",
    "outcome": "inaccurate",
    "basis": "O comunicado indica 12 unidades para o mesmo período.",
    "evidence_url": "https://example.org/comunicado"
  },
  {
    "claim": "Entidade X anunciou 10 unidades para dezembro de 2026",
    "revision": "ID_ORIGINAL",
    "reviewed_at": "2026-12-21T11:00:00Z",
    "outcome": "inaccurate",
    "basis": "A fonte retificou explicitamente de 10 para 12 unidades.",
    "evidence_url": "https://example.org/comunicado",
    "correction": "ID_DA_RETIFICACAO"
  }
]
```

Acrescentar registos completos sem editar o passado. Até 400 registos e 1 MiB.
Usar a mesma formulação para a mesma alegação. Por host sem www e alegação
(normalizada em espaços, caixa e NFC) vale a última avaliação até ao corte.
Empates são rejeitados. Cada registo substitui integralmente o anterior.
A correção exige outra revisão posterior do mesmo host disponível à data
da avaliação. A relação factual é atestada pelo revisor. O programa não
autentica o ficheiro, o momento declarado, a independência nem o documento.

## Interpretação e validação

- accuracy divide accurate por accurate + inaccurate. unresolved fica separado.
- corrected_fraction divide erros com correção documentada pelos erros avaliados.
  Sem denominador a taxa fica null. Sem avaliação não há classificação.
- Consultar sempre as contagens e cases. A seleção manual pode enviesar as taxas.
  Uma amostra pequena ou concentrada num tema não representa toda a fonte.
  Uma ausência de correção documentada pode refletir falhas de cobertura.
- Após deploy testar com [] e depois com uma revisão real marcada unresolved
  numa cópia de teste privada com fundamento e referência válidos. Confirmar
  ausência antes da avaliação e taxa null depois. Não inventar veredictos.
  Repetir a consulta e verificar a integridade da base. Reverter o PR remove
  a consulta e preserva o arquivo e o ficheiro privado.

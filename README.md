# 🌾 Raio-X do Crédito Rural

Painel que mostra **quanto crédito rural chega no campo de cada município do Brasil**: para quais culturas vai o dinheiro, qual porte de produtor pega e em que mês. Os dados são oficiais do **Banco Central (SICOR)**, de 2019 até o último mês divulgado.

**👉 Acesse:** https://jmarcelogomesparreira-ship-it.github.io/raiox-credito-rural/

![Tela da cidade](inicio.png)

## O que dá pra fazer

| Aba | Para quê |
|---|---|
| **Minha cidade** | Total do ano, principal cultura, área financiada, posição no estado, culturas que mais recebem custeio, porte do produtor (Pronaf, Pronamp, Demais), lavoura × criação, ano a ano, mês a mês e no que se investe |
| **Culturas** | Evolução de uma cultura (cana, soja, gado…) na cidade, valor por hectare contra a média do estado e as cidades do estado que mais recebem |
| **Mapa** | Todos os municípios do estado coloridos pelo crédito, ou o Brasil por estado |
| **Ranking** | Todos os municípios do estado em ordem, com busca e download em CSV |
| **Comparar** | Até 4 cidades de qualquer estado lado a lado |

**Feito para qualquer pessoa usar:** busca por nome da cidade, tour guiado na primeira visita, botão **?** em cada quadro e uma central de ajuda com glossário e dúvidas frequentes. Também tem tema escuro, modo TV e uma barra de navegação embaixo no celular.

## Dados

- **Fonte:** Banco Central do Brasil, SICOR, pela API pública [Olinda](https://dadosabertos.bcb.gov.br) (`CusteioMunicipioProduto` e `InvestMunicipioProduto`).
- **Cobertura:** todos os municípios com crédito rural registrado, de 2019 até o último mês divulgado.
- **Porte:** Pronaf (programa 0001), Pronamp (0050) e Demais (sem programa ou outros programas).
- **Mapas:** contornos dos municípios do IBGE ([geodata-br](https://github.com/tbrugz/geodata-br)), simplificados com mapshaper.

> O BC não divulga quem pegou o crédito (sigilo bancário). Usinas grandes se financiam mais fora do crédito rural (exportação, CRA, debêntures, BNDES, CPR), então o painel mostra o crédito que chega **no campo**. Comercialização e industrialização não são divulgadas por município e produto e ficam de fora. Valores em reais da época, sem correção pela inflação.

## Como funciona

```
GitHub Actions (todo mês)
   └── coleta.py ──► API Olinda (SICOR), estado por estado, ano por ano
                         │
                         ├── dados/brasil.js   resumo do país (carrega primeiro)
                         └── dados/uf/XX.js    detalhe de cada estado (carrega sob demanda)
                                   │
                     index.html ◄──┘  + dados/geo/XX.js (mapas)  →  GitHub Pages
```

O site carrega primeiro só o resumo do Brasil e baixa o detalhe de um estado apenas quando ele é escolhido. Por isso cobre o país inteiro e continua leve.

### Rodar no seu computador

```bash
python coleta.py            # baixa tudo (leva um tempo) e gera os arquivos de dados/
python coleta.py --resumir  # só refaz os arquivos a partir do que já foi baixado
```

## Tecnologias

Python · API REST/OData · GitHub Actions · HTML · CSS · JavaScript · SVG · mapshaper

---

Feito por **Marcelo José Gomes Parreira** · [LinkedIn](https://www.linkedin.com/in/marcelo-jos%C3%A9-gomes-parreira-101b352ab) · [GitHub](https://github.com/jmarcelogomesparreira-ship-it)

# Transparência dos anúncios políticos nas eleições de 2026

Scripts e dados do artigo **"Consentimento e publicidade direcionada: o uso de dados pessoais nas eleições de 2026"**, Trabalho de Conclusão de Curso da Pós-Graduação em Segurança Digital, Governança e Gestão de Dados (PUCRS Online).

Autor: Leandro Felipe Wermann · Orientadora: Dra. Janaína Pereira Claudio

## O que tem aqui

| Arquivo | Descrição |
|---|---|
| `coleta_anuncios.py` | Coleta, pela Ad Library API da Meta (v27.0), todos os anúncios sobre temas sociais, eleições ou política veiculados no Brasil de 27/09 a 03/10/2026 |
| `filtra_amostra.py` | Classifica os anunciantes, seleciona a amostra (100 anúncios de campanha de maior alcance, até 5 por anunciante), busca os detalhes e aplica os critérios de análise |
| `sorteia_outros.py` | Sorteia 30 anúncios de anunciantes sem identificação de campanha para conferência manual (semente fixa) |
| `dados/amostra_top100_anonimizada.csv` | Amostra analisada, com anunciantes anonimizados (A01 a A42) |
| `dados/resumo_filtragem.txt` | Contagens de cada etapa e resultados dos critérios |
| `dados/coleta_log.txt` | Parâmetros e data da coleta |

## Como reproduzir

1. Tenha Python 3.10 ou mais recente (só biblioteca padrão).
2. Obtenha acesso à [Ad Library API](https://www.facebook.com/ads/library/api/) (exige confirmação de identidade pela Meta) e gere um token de acesso de usuário.
3. Salve o token num arquivo `token.txt` nesta pasta, ou na variável de ambiente `META_TOKEN`. **Não publique o token.**
4. Rode:
   ```
   python coleta_anuncios.py
   python filtra_amostra.py
   python sorteia_outros.py
   ```

Os dados brutos e as planilhas com os nomes dos anunciantes não estão no repositório. Eles são gerados novamente ao rodar os scripts.

## Observação sobre a anonimização

Os anúncios analisados são públicos na Biblioteca de Anúncios da Meta. A anonimização serve para manter o foco da análise nos mecanismos de transparência, e não em campanhas, candidatos ou partidos. Ela não impede a reidentificação por quem repetir a coleta.

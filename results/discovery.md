# What `nobody detect` finds

Columns of 200 invented values each, looked through as `nobody detect` does, by Postgres. "Rows" is how many of them it counted. Made by
`tests/live/discovery.py`. Every kind has columns that it misses, and they are in the table: a person has to read the list
of columns, and `detect` only helps.

| Kind | How it is written | Column seen | Rows | One of them |
| --- | --- | --- | ---: | --- |
| email | users.a | yes | 200 | `bedul.tzpjkbvo@iocoleg.example` |
| email | log.b | yes | 200 | `mail to <gorifkd+tag@vytuqgekl.co.example> failed` |
| email | raw.c | yes | 200 | `{"who": {"address": "cwkp_53@kjkfr.example"}}` |
| email | users.local_only | **no** | 0 | `jawmzfjrc@localhost` |
| email | users.hidden | **no** | 0 | `epihn at tzhmywp dot com` |
| phone | a.plus | yes | 200 | `+1 383 860 8563` |
| phone | a.plus_joined | yes | 200 | `+493474297636` |
| phone | a.brackets | yes | 200 | `(617) 242-3570` |
| phone | a.home | yes | 200 | `0209 584 7222` |
| phone | a.home_joined | **no** | 0 | `03157959480` |
| phone | users.mobile | yes | 200 | `04865112269` |
| phone | a.us_dashes | yes | 200 | `741-396-6398` |
| card | a.groups | yes | 200 | `4225 1087 3685 7295` |
| card | a.joined | yes | 200 | `5008871293670043` |
| card | a.dashes | yes | 200 | `4889-3907-3293-7449` |
| card | a.in_text | yes | 200 | `paid with 4628 0480 7047 6349.` |
| iban | a.groups | yes | 200 | `FR87 3362 3857 9963 4583 6414 324` |
| iban | a.joined | yes | 200 | `NL68ABNA8263665143` |
| iban | a.in_text | yes | 200 | `to GB02 NWBK 9162 7635 6008 09, thanks` |
| ssn | a.dashes | yes | 200 | `710-22-8038` |
| ssn | users.national_id | yes | 200 | `57865690295` |
| ssn | a.joined | **no** | 0 | `129967987` |
| name | orders.customer_name | yes | 200 | `Hfii Bsrpexynx` |
| name | users.lastName | yes | 200 | `Jrkav` |
| name | a.display | yes | 200 | `King Fhmjzd` |
| name | a.turned | yes | 200 | `Amlgtchl, Mercedes` |
| name | a.elsewhere | **no** | 0 | `Zoltan Ijdcv` |
| name | a.given_alone | **no** | 0 | `Cristina` |
| name | a.in_text | **no** | 0 | `spoke with Meunier Ifnyj today` |
| address | a.english | yes | 200 | `203 Ocjva Way, Yrwdiezhg` |
| address | a.german | yes | 200 | `Jsjwpynweg 83` |
| address | a.french | yes | 200 | `34 rue Avlpqv` |
| address | a.spanish | yes | 200 | `Calle Tpfacfr 183` |
| address | users.postal_code | yes | 200 | `69126` |
| address | a.postcodes | **no** | 0 | `74822` |
| address | a.japanese | **no** | 0 | `6-10-28 Zapxh-ku` |
| birth | users.dateOfBirth | yes | 200 | `1961-05-13` |
| birth | users.dob | yes | 200 | `11/07/1970` |
| birth | a.day | **no** | 0 | `1999-02-19` |

29 of 39 columns were seen.

## Columns with nobody in them

4 of 19 were suspected wrongly. A person clears such a column with `reviewed`.

| Column | Suspected as | One of them |
| --- | --- | --- |
| t.uuid |  | `76bbc60e93144f8ac59b1edb95175ea6` |
| t.uuid_dashes | card: 8 | `77467607-8295-4480-a951-958491403583` |
| t.time |  | `2026-10-13 14:37:26` |
| t.epoch |  | `1891596844` |
| t.epoch_ms |  | `1858636981518` |
| t.ip |  | `114.93.165.151` |
| t.version |  | `20.10.5` |
| t.price |  | `8110.76` |
| t.order |  | `ORD-9786-752351` |
| t.sku |  | `OAD-0521-IP` |
| t.hash | card: 1 | `c2892a0f6cf98d5e3048b1b45ece07aa7bb29c1c5df1a4dcccca699b10c333ac` |
| t.url |  | `https://zgidb.example/hdaexanc/8150` |
| products.name |  | `Oliff Lamp` |
| t.title |  | `Tlcmangz wttiulcpo ollfv pmma rligxbnkl` |
| t.point |  | `33.76513, 128.53179` |
| t.handle |  | `@gzmjdvd` |
| files.filename |  | `qtxhn.pdf` |
| t.barcode | card: 14 | `1283647945124` |
| t.long_number | card: 7 | `2149784260429779` |

# Accuracy of nobody-check

1,200 invented values (emails, names, phones) at random places in 32 MiB of random data, for each form. The lookalikes are the
same values with one character changed: none may count. Made by `tests/live/accuracy.py`, which shares no code with the checker.

| Form | Put in | Found | Missed | Lookalikes put in | Wrongly counted |
| --- | ---: | ---: | ---: | ---: | ---: |
| UTF-8 | 1,200 | 1,200 | 0 | 1,200 | 0 |
| UTF-8, across the edge of two pages | 1,200 | 1,200 | 0 | 1,200 | 0 |
| UTF-16, little end first | 1,200 | 1,200 | 0 | 1,200 | 0 |
| UTF-16, big end first | 1,200 | 1,200 | 0 | 1,200 | 0 |
| Base64, at any place in a longer text | 1,200 | 1,200 | 0 | 1,200 | 0 |
| Base64 for addresses | 1,200 | 1,200 | 0 | 1,200 | 0 |
| Hexadecimal, small letters | 1,200 | 1,200 | 0 | 1,200 | 0 |
| Hexadecimal, capital letters | 1,200 | 1,200 | 0 | 1,200 | 0 |
| URL-encoded | 1,200 | 1,200 | 0 | 1,200 | 0 |
| In JSON | 1,200 | 1,200 | 0 | 1,200 | 0 |
| Emails in capital letters | 400 | 400 | 0 | | |

## Forms it does not know

Said in [LIMITS.md](../LIMITS.md). Measured, so that nobody takes them for covered.

| Form | Put in | Found |
| --- | ---: | ---: |
| Compressed (gzip) | 1,200 | 0 |
| Encrypted (here: XOR with a random key) | 1,200 | 0 |
| ROT13 (leaves the digits of phones as they are) | 1,200 | 400 |
| Backwards | 1,200 | 0 |
| Base32 | 1,200 | 0 |
| Base64 of base64 | 1,200 | 0 |

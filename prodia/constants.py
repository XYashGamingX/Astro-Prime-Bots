"""Minimal local stand-in for the discontinued `prodia` PyPI package.

The bot imports only `from prodia.constants import Model` and reads
`Model[name].value[0]` to obtain a Prodia v1 model identifier.  The upstream
package is no longer published on PyPI (`pip install prodia` ->
"No matching distribution"), so this shim provides the same lookup with the
model identifiers documented by Prodia v1 and its community clients.
"""

from enum import Enum


class Model(Enum):
    ELLDRETHVIVIDMIX = ("elldreths-vivid-mix.safetensors [342d9d26]",)
    DELIBERATE = ("deliberate_v2.safetensors [10ec4b29]",)
    DREAMSHAPER_6 = ("dreamshaper_6BakedVae.safetensors [114c8abb]",)
    LYRIEL_V16 = ("lyriel_v16.safetensors [68fceea2]",)
    ANYTHING_V4 = ("anything-v4.5-pruned.ckpt [65745d25]",)
    OPENJOURNEY = ("openjourney_V4.ckpt [ca2f377f]",)
    REALISTICVS_V20 = ("Realistic_Vision_V2.0.safetensors [79587710]",)
    PORTRAIT = ("portrait+1.0.safetensors [1400e684]",)
    REV_ANIMATED = ("revAnimated_v122.safetensors [3f4fefd9]",)
    ANALOG = ("analog-diffusion-1.0.ckpt [9ca13f02]",)
    ABYSSORANGEMIX = ("AOM3A3_orangemixs.safetensors [9600da17]",)
    DREAMLIKE_V1 = ("dreamlike-diffusion-1.0.safetensors [5c9fd6e0]",)
    DREAMLIKE_V2 = ("dreamlike-diffusion-2.0.safetensors [fdcf65e7]",)
    DREAMSHAPER_5 = ("dreamshaper_5BakedVae.safetensors [a3fbf318]",)
    MECHAMIX = ("mechamix_v10.safetensors [ee685731]",)
    MEINAMIX = ("meinamix_meinaV9.safetensors [2ec66ab0]",)
    SD_V14 = ("sdv1_4.ckpt [7460a6fa]",)
    SD_V15 = ("v1-5-pruned-emaonly.ckpt [81761151]",)
    SBP = ("shoninsBeautiful_v10.safetensors [25d8c546]",)
    THEALLYSMIX = ("theallys-mix-ii-churned.safetensors [5d9225a4]",)
    TIMELESS = ("timeless-1.0.ckpt [7c4971d4]",)

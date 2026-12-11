"""Bazaar bot for the Monte Carlo Cup (heads-up NLHE, bazaar variant).

Self-contained: only the Python standard library.  Paste the whole file.
Equity: a precomputed 169x169 hand-vs-hand table (preflop) and a fast exact
evaluator over the opponent's possible hidden card (postflop), weighted by
what its pick and its betting say about that card.
"""
_HVH = (
    "eNosvAd3o9eVpvsPpm1Pd69Z3S2VcqlKpQqyZVuqwEzknHOOJEgwEwxFMIEAAwAmEDnnRBLMFSW5Z3rGbksl27JlWbYl9/S6a+au"
    "7r4/4b6HapTXMnZ9KPL99jlnv88+54PmauVirVGtVavVWjnz3vKyx+Nb9Xq9vpWU+87i4vKKd3llxbuSnJu+5XYvebwIPKm52elb"
    "s+6FJc+yx5t1z05P3pp56F5cWl7OLLofTk/cnJ2bX/J40ovzc9Ou8ZsziFYyC273zJRr/Nb07PxSetE9h5/hGrv1cH4ZV+ZINOm6"
    "tejJLJDo4czMzPTNleT8/Ny8e849+/Dh3A2he8KilvLZTBqlt8P1DyMGpYDLovX2dN0fGnjFpFEo5FKxVCLQaTRXlDKZTCIRSwQK"
    "iVL+ulQilZBIxJWIBW8IxCKRWCzisCQiIecNEQKJiEETCYQC7pu4IJFSe/Gex+O/KcS13i4BH394nDeEYnF3l0BAQh7/DbGoq/27"
    "AK83JA/ucdn4NwJy7VWJ123WKIQcJpNO7ZxnjA/ZzRadFn9ULuff6xVQTaf0dD3Q96legVCpTCoRCeQmifR1qUwilUKrWMcWC9+U"
    "QBkiro4pEvLeQiCTihkqGgLud7Jpyl4h+Y1viUQSCUXZLUTE474pFkt7lV14TwS9KZZ0KTsEwu+0viVrl93jkECAv3pVFo64tXIR"
    "jwjtCrIejtstZoPeoNerNycYIxa8/U/Vjr+X87lMGrW3+4HSrBe9ThIN5VKxXsMRvEWSJhVDqIaFXyEWk1tiadQ0/P43heSDVJWy"
    "lySR3ISEplL2XCq9invtVaqQUyFy+JZU1qOCbKFIyBcIr8ra5LL7AoyAQCQUvi7MpFNuMYeMfG93mLW8PG40aDRqtUYVnmW6R3R4"
    "o1KrlXsPXbQ+pVqlVqiUctfggOWvGczerq7Otja+Rimlvcrj8vHjBEy1XEJlvcIV8PHbqAqFtJvJepUPGeJeuVzeyeGwXuMJhMJu"
    "3GEbj8thv8oXirrkUlk7HxHnNZGkQy6TtHF5PB6H+5qkQyIW3+dy+ZgxvNf4pXyhMseg4rd2dSRZPu/aGKSplCp5bJ6+vDKiUpCX"
    "LO5+SF3qk8kUcplcklqan+nVI4eYwQrXYL9Z9f3erva2B/c/pMkxM7r+gcHm8vm8XqlUJOygvcTk8Pj8TimmcBud/jKbw+d1SCVi"
    "6T0M4svQ1IbpI77LYjGZL/H57bgi+ZDNYrPZV/j3xSKh+KdsDpvDYl8RNWrVg2M3pbers7MjxwluBLcm1CqVRqXMeli+df+4WqmA"
    "6szSPMO76pArlBBX8C25qct6qRyXlBWfZ+Fhr0woQaRwDQ9a1MLvd7U/aLt/t0cuEwt5nS8z2UhJFxaimP+A+jKLy+O2Y6pLhPcY"
    "9CscvuAykEA28wpf+AAB0gid7Jf5D3BzEskHHBaHw7kiPDxoHp2dz/V0dXa0FbnBwObO3oQSwy0v+jirG4HtSeRXrSyuLDLX1oID"
    "yK5KVoU2unfDANlKVXNtZclN8colMpVS1vSve5fme/kisQwzZGjIphaxvodU37/biaUmFnDvv8Rgc7jtZB2KBPcoLyO9bWRVSkR3"
    "kW0e74GcBJK7DBbriuCeSCSE7A/YUPqy6Ojo6PTi4tFcR2d7W5W7GdzZjuxNKpVKRXmFs+Hf3CWylfKy18NcRzSkUKrl1dUVD3N1"
    "I2jCx1QH697lRbpvQyZDRg+CG7gJqo8nkauU+4HAhndpgUIXQrZr2GnXiNnU792/e+9DDLBEKuLz7hLZRKgMsu/SkO02LE9IFX1A"
    "R37vY3mSuvJTJmSLTo+Ozp88efLM3d7W3uBtB7e3w+HIuEIpr3k5G1vBnTBRimCJtbG+uRMexNDvr60ss1f9mztmLK9D5HCRDtkY"
    "evlhYM3rWaCsbfCR31YwsO5bXqCs0jFJWv5gYNW7vNDdIxBJXENOu07Monb81b27Hz5AaZNKhAL2hy+xOfcxC2RiqZD/IeYvMiqS"
    "4qLwJ0zWS6Lzk5OLJ0+fPn0+13a/ydkMbu2GoHRCLm34WOv+4O7eXmhcLqv5llhrAeR3z6mQNVd9S8z1jeDOnkWpaEHaIm1tI7it"
    "UshbwTXvyiJ9bWNToJa3AmQiLPau+pkyRSuwAaFLS92rPSLJSTAQuLyl7k6x1OWEaimb0tn2X+5+cA+TksxfHu+Df2DfFQlFWFti"
    "ofAnjJeEF2dnEPrs+Ucfue/vc7aQ0b3wXiQyIWn6WBuBze1QaG9vXFL3LtHXNza390J7g9J9/Eaaz7+5tbNjVhwhvQtE6NauUn4U"
    "XF+FbEySHSHRRqYFBdlmKY78GxurnuWFnjV/r+R407/hJ/ntCXRKjoNBv9+/5l3ydLeRXNt0Uh61s+3ef/nph6iuUkhFUf3J30ue"
    "PX3y+Nmzjz56/sknc8fsXSQ0GolGY/HJo3X25tbWXjQSicUnWmsrzABSGAlHYoMHaz4P0+dHGNqznyBt88y1QHA7vKc52dpY9ywy"
    "L0cCedv0ez1LjHX/Voh3tBnchLQlchO0k83NwAZ+yCI1sN17ur21ueFfX11eoW13nW9vbwb8/nXf2hqtE6vRbpQLWJSujrbvqz0P"
    "By06pQxTm8uYe3uq36RSIPNsNnVy7B2HzWww6PRarcpmtVyHTel1Wq1GRf7/pl5HXlqdRqZRKW6ptBoEWplUrZJLbsEvcEEswPKS"
    "yW5rNPgYn4PKhrV+S6XWarlsuVwpk8ukt/A5NktOKrUc1zQ6Nl0hJy+pTHFbT+uVSPD+8m+u//Jfjlut1sH+fvPg4PB37mKhXCEw"
    "VW9Uaok7Hs/Kytra6ur6WiXmvgU8WvH5Vld9leT87K1596LH511drWQWQFYPFxY8vhVvMTP/ECz10L0A7Cqh+IKlbgOslr2FzOIi"
    "8Gni1uz84kohvYhoGp90Ly0Xs4uLC/gZrunbSyvlnGdpAdAEYLrtK6SWFnBpYc7tXrg5te6bnxofHBzoH3DYl2Vui1Yu5XNhE70L"
    "risGlYTHYcFeO6f12le1pBph0UtGYUhvfmdZCuWQRCiTXJWhpqoUSruAhQV8TSjDFbkNLCWW8K7JpEiZlUXHIhEJr8PdlFY6FWSA"
    "RXJdJpdb6RSUIbFILLyuUFkp3ZelC8v9utLc2SEghAZyEV+divt9UxPDzkG8HNvyMAgFI89hs3q9QdZEnwWIYjQa9fOuoVcUEi6X"
    "xaDTOkcVZtkbEKsgYp0SvUD69qVQpbJfqAfo4dfjDhR2rg6B6B2oVqpsTC0DQgXX4bsKK11Dw+IWC9+RK5U2uoYiIbLF7yiVFqq6"
    "F/YK5ZJ3VKYuJam4KFcy2VVXbnfXNzo40Nfv6LdHJanUnFjIYTNg/ht7rMVxcBSmnlaztveQ4QCU6jSYsAsup+XveHR8htLd6eBr"
    "FOzXhJeUJ7HxVAoaCBQoJ5NaGWoFFSgH5pTJzTSligK8IPQkNVGUyh6CoG/ic5YepQKgB2C6KpdZepWKTgGhJ8FbclOXTN4u4oOd"
    "ROKrrnokHFt19PX32/ttWXGhUHFzWIC53u5gjAVC0WnVYCZlEIiy4lCqCEvJt9NLbpoROQQUqBdcg1b13/RSiAc/MLOUUkn3a6AQ"
    "/HAzVSERd7Ne4/JhhKYeuULayWa9jkho7pHJ5B2gjdcFIpGxk+AT55KexKZOLJ0HoCce/3WJAfmU3+fxQC6C18b3w5F42ms1W2xW"
    "U15YKtcO3JSebvzWYIq1uh4cVxE7lQcTCzTvuoMMqVK2nVmep/oMBEPkylCBeL1MBPeRK92u76CkA/5+19AjEwt47S+zCEtpOyVS"
    "oeAB7SUWh8fTdWD9i+8zqHB3gaEDU1Byj8WEuwu0BERE99hMNusKXwN8ApSwLqFkrJWMp7MZr9WC6VjmN2oHrXM3stPZvlPg+oOb"
    "O5dQotjKrjBQ8J0q8KgiVET5X103YeqplJGqbwWIIpeSK3uN9RVACY+4O1QP2bRi9g8AgG339Z0ywlIPrhDZJFVSMWSDnnj6dilB"
    "lHsM5it8oYGYvVQK6uO8ItA8wDKSAAHZXO6VidNUIp3N5lbMFqupJtpvHp4+euTuBPPtFDj+ze2d8ARZNLtFL8cPC3WShb8HtCP2"
    "akagijTWfMt0nx+fUirD+4CSeeoaXwqv3zsIriOiMEW4ie9Uc6g/uH///j09kSMS8O5dYXG4OqJaLhbeBT3x9Q+wcCQyyYcM5qtC"
    "7QMJmfmyD1hszisTF8l4JgulPrPZ1BS2Do7PHj956u7oaNstcQJb2ztwU4z9dmGFHUB+I06Md6juW4G9bu1aIDTcWFvxMNb8QcC2"
    "Mny4QfxmdYMvRa5bEAoLXWNIFKroIRBl1bPUQxGKpVBt10s5tM7v3bt3V9sGocg298OXOTwd0UZY6kMGhv4e6WkwZX7KYr888SiV"
    "yOTS2VzeazYeCo4OjwmigKUehCpsWPYOTHNCId+peJj+4NZOODygkO7VVpeZ/o3t3bAFGd1f8y4ziLtDaRiIskxYalOoVEQOSUYX"
    "qWt+pkIVPgr4N1aX53vXKGJp5DjgvySr3k6x7FK1HKrb/+reh9r7ksvuiye4+zJPDSohVVUo+oD50viTJBn6TC5X8BoO+Uetswug"
    "1LPn7ge7VSYoZCcSCkcmpRDK8vuDBAGdsr3GqoexCsQO7VkUkYM1zzJtjQC3ShE+Jg5OJ7JF8j1kFLKpAEK2MgJiWgdn9a5uUCTR"
    "I+DTmm9lnrLRLY2ebAYCgJJlT2+HbI6olvHoXR0P/upDFYSi2kuEQuEHL01+ks1kC7lCvlAqr5yJLy4uHj97/uyjjz927+2zgzu7"
    "4TgIJTERbvrYwa3tSCwSjTsjzfUVzFHkNxSxxw/8a8us1QAhV1302L+2ssBc82/t7kmjx1ugvmXWemB7VxA73twCPi0xcEuM+Mnm"
    "pexlenCTkjjb3vSTabFC3+5Jnu1sBoLBjdXVNXrPnGu4z6QQsFGt2/+r1u8ZsBhVMomQz2OuCGcnhgcH+/rsNrvVPfF2n1FBKgyH"
    "Q7cPma+jjQag6HQqY59WfQklgBO9xooFfov01Pif3CpRKuV3NPicXi82CWCksltamISeb+QqCVzcUeOjPAMbxQwYclur03ONbOLF"
    "crnsjk7PMdJJCQSIECjR9kqUl5cUihtzmwHvwkPX+OTE+PjIqt4zaDVq8SPEIq7XfaPfrEPLKxYKWHN2yw2bGevNaDJqXCa9/rbJ"
    "aCShcUKt1qnv6I0Gk8lkHFJK1CrlD6HSYDI4pVKtWiX7oc5oMJqcEqEGHaPyR7hiHBDwNVo1Ft+P4M+DfJ5Wg3+lVL1vNA7wOEAv"
    "Yiuq980OFkOOzh0vjfq9T//8v4+PTloHBwet1uFvPv0GKNXaB0gdHf7u1+5soVRr1uvNZrVajtz0rHi9a2sb6+u1Stx9e3l52bu2"
    "uu6vVVLzD28vLCz5VtfWK2CphzO33PPLK6urpVIOgev2w/klz2qpmF1CNHVnbmHRUy7llpfdD2cmb4OyyoSYwFlTM7c9vnIlv+IB"
    "Wc3Ozd3xVcqZJc/y0oJ7YXHp9kw0sT43NT42PDwyPLDlintnJsaGhpxDw4M72yq3VimToEPn0JfnXa+rpSLYGZvVMzmmkr0JY9Vo"
    "NRrt6JBEJLuuVl3y6KBTxJNJbsBqcc3RJ2TJZZKbMnxS09/HZSvkUuEtpUqtdvSxmWSspbfVWnW/ncnAYEvl8lv4mJ1BI0CDSXJL"
    "ZwdLXeIo/ubGTDofXp8cGR5yDDkdIVd2xzc6MjjgGBjoi0XkKTd4BxDNZPjX91hOE8bXYDToltwu+8sCHpMJlOoddgg03DekUtI7"
    "KwYcPDVLdBW4i6G0W7lqmhC8BLBT2YFPdLH4u8huo6tpmF7APIWiz0pTfwd61xXqPivwSSonNeodldVMUfZc7nBJZe9M5evx5PqQ"
    "cwBI6ohMlsOJVbBpf1+/PZ+U5spuLofBoNMpO4EYa31Qi4Wg1Wt2t9KLDNNlEvX65UWXXft3jF46pbenq9/OUshor4NCpHKZ3cpS"
    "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"
    "xmI6yOPeLCil3FRpAEx9fSydVkkX39Tgra2PrtdraDLZrSVg3v7Rz+qN1sTEeGGpggr/Sb1+MD4+UcjNkwpfIwHMKPGwWH5cqTVh"
    "v4SeHpYeF6v7sOZaNZ/OzJzmS83hkRGUoIODhgqqOXwuoSfkVBiRmKz9+WIun0sdbvH5BqMFVoCXW8B+i8nkku2mAQcT2t7VGAZJ"
    "k9/HBUvJbxuIYw30Mc1allLxnqfZrB8cHf+seeYie081GNPxx83TqUlXKbtYrDZbJJiaKGRSCyj+zxunkxPjZJfBXa4/r5+4XJP1"
    "SiGbmUXHfwKWajQALJnpR6UTOC2pnNCtfQzVArBKKZ9NHfL5JosdvSnxcTfnGoCWbCMOO/sZGsZNnZFsPQ0NDrD1TMUdk/Py6/MD"
    "PANTpfrRKnz3EEXpH5/Nzs6UVmq15uHZ6c+ezj6cKuVWUPyPTj95PDMzW8qlluq1g6OPH4Gr4OG55Wrj4JMns7OzzQpytVBrPns8"
    "PT3VbFZwba7x7DFYCj+5VgVLPXk0MuECpJydnxwfGTwcnvAIpo//HbgJS02MkL3DIQeDeYugFAGrkQEOR/lDy+jI2Pj4yMgwl6fT"
    "vv/iD199+advv/n2L//f40dnoKfffPX1t9988x8X5yef/eKzz7748utv/vzvZ+fHn/78nz598Zsv//DNv52dHf/ms1/8j09/9Zsv"
    "vyabVL/9/Jc/v9yX+r9nZ2e//eLzX/7if332uz/8P2cXp7/7zRefg6U+//pfTs7BVV988Tlg6ld/Ojk5/cu33/z5mz8SlkJeyNNS"
    "B+SBqczNwGaL4Eqz2WzkfLc2YaZVsEuzUV713Z6vYf3sHxwc/+yp05meKxbK9eZB62dPhwcBJZni/9/SmS+3cV1p/Blmamrmj8lY"
    "Saay2YknNQ+Q8RJL3ECCIClKpEiJC0hKpLhvILXAdsJEFgkCIPal0Q10A71g33fusq1EpHbJ1kbKqcrMJFGSN5jvwFO2q3yrIfPj"
    "wb3n+51zb1+LSiy1XZqcYDz2ZT+eJTeLtCHmdi4TZ22XpqYRa7d3iRfD+NgUj9nr9c7xcqU4eTkYDAJK3LNiuTg6rqCA5AMcM1ku"
    "DF3K5TLpTDYVT7SDUFKEdoR6S9/54KNR2isbvTTU/9573z97CZnr0qWRYe0HH3T88JokkbtHEntSZcwHWhblaCS+K5XGGfeSjw9J"
    "kdiOWBzzOh2LHIc5uwXa4OD8i5wARBGLqAHh2gtcQKrgY3B3D6jAH6oGMcDqYVyuaaEYKI4S4AMEPOMFtjCUz2eymWQqHmkt6d/3"
    "+by1do89VfdhbzIBHI1Ctu69f3kfDqKls0b9v+j6xfeX6JROFFHcD4kFZkkAhoSjsb1gKO91g5AQxPBOMJiF0HmUpHJkm+czSEHW"
    "WeqibAeEAs+6XTYgirjJ84WAn/agZjih5A8WeZR6gJJpfxnIIggBnk5vXc552WIxDzwllmouVPWM1+Nye5x2S6zO8SEAxUOIYk+v"
    "138Qo9QZhWzd++/9U2+pUChvbW5tba801ifO2m0Ot8cLLtb2x4yd8HOnx+u9NtgfX1/t2LDYMFoY7E+YDLRHYnN6x7XajAVQ0mam"
    "jK8dTNs21tduwuvtPUNDaZsVo8+aTZaOfm0WUELO32JqudCXs9usNto/aW660KdfXJi62He2VVX/nZMf1XZs4O5dZz/80dmT53pq"
    "lyKc6/mg40dXywFqOQSD4vrEWLInkylW6LXqlYY6d6QT8AR6Yq4PDTgVQ4fFZnN7vQvaASa2vt5msTrczIRWS1Cy1g6vd9Hrb2mz"
    "CZU8WOrcsNaXAYYYQE8bpweGfFl7DVFajK3n+1jIBmetrqqaa4RC19K0NTf8W/2pkVN0wORCT1fXRz/u0kLp+QtU8/+yHVBS9sNB"
    "RVFen7gsXMmzAQGTIWQYH0tEz6WyiPYWVNe77dJpq8PpZlidFlASXj9tsZPQIXh9zLhGWzseTCeWpVZUu8nqAFH4fBlLjZ7MsCYO"
    "LGWhrR2Tpq+fg1K71bh6Q63uH/gtEcpAV5u68a26OjqL13uhr7er++RPuoehlFpR50D4P4HXl4O1DqV1apy/EsqjXA9R42Sc9+nS"
    "nAAoEW2IdVTpTuTyFahurGe8Tuk0yNXjmwSUMB6SbXN4RoaGQOoR43obZPcCAH1sArLbTJYzg/iYL7NhApQYNRcGWZbNOKxmww1k"
    "SK3BsKa/NNDd3tx4AsY/Mkz4dL67+9TbPcMjWoKSvt7ejzrf0cMkNiE0GGKmpvmrkgjZNSqZ4tll2k7GMw8RCkEJbZ15J8YzkH2W"
    "3hTEvG6kakPuwDxwj4CegPthuLvd2UuqGW/MbNCYLWcGEOtatFdJqBYohWib1n7b0tI3aLNarPr+rvaW5rcaGi6NjoxQG6er69Q7"
    "PRcBJXUQ2gMqAeaB9fdEfPmhqSn+qhhSNsWQEBSmJmGFgVCJD4KfJiawYnWBHOqkYHB8Ag7qXUj7kKCCl8fzqUREPkNze6WhgePo"
    "ZZE2m8PVO6T1g57c4TXNhh1zlAM9MXHTmtqsOT/AoUxiiaXULX0DWPUoKUDRjSfq66mWQ0zPdXfhq68dy6w7j6/+ZOfbn4TpTBZK"
    "OyUxOxPUSyhJd2VJis/O8P5rgqRQtKMz0wHwErGUKEZnpkI8yywKeSEkxaenZMhmdDm/EIpNT+cL6Xgk2pUlllL5Oc4HpRqbs3No"
    "hHrDLKaz2to6oPUDVTk2tWFQqweGgkG6w+l6W4vqew2Nl4mlLjWe7+459dPz1NwfrbX3Gs6++ys4VCyZ2guH8wtzwq9kSYkldxUl"
    "i0HgY7rzbVcJZ+fnACWo5MMVRc7OzYqCn7kiSCUxnJmbVcAazFWxHJKzs7MKRgF2sSCEsjPTsPd0IhHpps5lK+pA1MieeKtTox2i"
    "E4v4L6bNGrV2JErHhYlQVD9oapyYmKSGU2Nvb8O7F769hGBUdaGvruvnv4GvxlOpzF6isrwUWpEUjNJ7scqSTgj8GtLi6Z1oeWkR"
    "1funogwEjJZ1i+Al3/UQCuloYXExTNX7x2CpSHlJJytiECwllZXS4gImlSjy/qWSWJydB5PkUNnHeysrKnVIRBmBP5buUI+MJhMx"
    "ApS4XvW2qmWG9mSnJy839jX+x8DUzNTU9NTkuGpQ1fufKyikSWh2f0u3GALmhePJVGZ/Uwdtnwoyva+8W9UtCH7vJ/AsyK4sLpDQ"
    "TxSEfqcCzMNPDOjxaLe6QEIDAe4afoeKbgHLVKIGWrhamZ2vFeySICxWK5MzBVhTjaV6f92kzmbS6QTdhKn/UZN6msRNTV2+1Njw"
    "swH8y8TMzOTEqKq55+d0avzF66Pj49d/L2XvHj56+PTF0avj478VMge3D+8+evrs1aujN/nUwe39O3cfPnn28tVfcqn7GB3cewCW"
    "epPLPb1/9/atw/sPv3r+Jp8DId358vODh0+e/ymfffzw0d2D33158OT5H8FVRE8HB3fuPnudyRJK1Vjq3je53DdgqeOjl18/eqqP"
    "weoJn2KRSER41wh4koHLsUhU/OznVwAlciQSTSb2tsaQkAKIIjVOqmOMW8fyISUcje5WRuG+i3B3/Lmt0iVgiG0e5aoS2ypd5lmP"
    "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"
)
_PS = [0.5144,0.3231,0.3317,0.3429,0.3415,0.3468,0.3696,0.3918,0.4174,0.4439,0.4724,0.5036,0.5468,0.3599,0.5470,0.3509,0.3621,0.3606,0.3663,0.3755,0.4007,0.4261,0.4527,0.4814,0.5124,0.5555,0.3680,0.3858,0.5786,0.3808,0.3801,0.3854,0.3947,0.4068,0.4347,0.4612,0.4900,0.5211,0.5639,0.3788,0.3967,0.4137,0.6107,0.3985,0.4049,0.4137,0.4259,0.4417,0.4708,0.4993,0.5304,0.5733,0.3772,0.3955,0.4124,0.4308,0.6399,0.4229,0.4322,0.4450,0.4604,0.4778,0.5088,0.5399,0.5731,0.3823,0.4005,0.4182,0.4363,0.4537,0.6682,0.4504,0.4635,0.4792,0.4963,0.5166,0.5500,0.5857,0.4035,0.4088,0.4268,0.4453,0.4622,0.4796,0.6975,0.4820,0.4975,0.5149,0.5356,0.5590,0.5964,0.4252,0.4330,0.4386,0.4570,0.4744,0.4915,0.5088,0.7257,0.5165,0.5334,0.5539,0.5778,0.6063,0.4492,0.4568,0.4651,0.4717,0.4890,0.5064,0.5239,0.5417,0.7544,0.5539,0.5741,0.5978,0.6264,0.4740,0.4818,0.4902,0.4984,0.5051,0.5229,0.5405,0.5574,0.5768,0.7787,0.5834,0.6068,0.6360,0.5012,0.5091,0.5174,0.5259,0.5343,0.5422,0.5601,0.5770,0.5954,0.6047,0.8035,0.6171,0.6458,0.5311,0.5388,0.5470,0.5556,0.5637,0.5737,0.5820,0.5996,0.6182,0.6271,0.6363,0.8281,0.6557,0.5716,0.5794,0.5872,0.5954,0.5958,0.6070,0.6174,0.6264,0.6452,0.6542,0.6633,0.6728,0.8551]
_CL = [0.5000,0.4710,0.4622,0.4513,0.4428,0.4307,0.4211,0.4082,0.3937,0.3816,0.3686,0.3541,0.3336,0.5290,0.5000,0.4714,0.4603,0.4523,0.4413,0.4282,0.4176,0.4031,0.3911,0.3781,0.3637,0.3436,0.5378,0.5286,0.5000,0.4692,0.4613,0.4511,0.4390,0.4245,0.4123,0.4004,0.3876,0.3731,0.3530,0.5487,0.5397,0.5308,0.5000,0.4701,0.4600,0.4485,0.4355,0.4198,0.4104,0.3971,0.3829,0.3627,0.5572,0.5477,0.5387,0.5299,0.5000,0.4632,0.4522,0.4397,0.4252,0.4125,0.4015,0.3875,0.3698,0.5693,0.5587,0.5489,0.5400,0.5368,0.5000,0.4560,0.4439,0.4300,0.4190,0.4051,0.3930,0.3739,0.5789,0.5718,0.5610,0.5515,0.5478,0.5440,0.5000,0.4485,0.4347,0.4241,0.4118,0.3971,0.3801,0.5918,0.5824,0.5755,0.5645,0.5603,0.5561,0.5515,0.5000,0.4393,0.4288,0.4172,0.4037,0.3845,0.6063,0.5969,0.5877,0.5802,0.5748,0.5700,0.5653,0.5607,0.5000,0.4338,0.4225,0.4100,0.3927,0.6184,0.6089,0.5996,0.5896,0.5875,0.5810,0.5759,0.5712,0.5662,0.5000,0.4231,0.4108,0.3935,0.6314,0.6219,0.6124,0.6029,0.5985,0.5949,0.5882,0.5828,0.5775,0.5769,0.5000,0.4115,0.3944,0.6459,0.6363,0.6269,0.6171,0.6125,0.6070,0.6029,0.5963,0.5900,0.5892,0.5885,0.5000,0.3950,0.6664,0.6564,0.6470,0.6373,0.6302,0.6261,0.6199,0.6155,0.6073,0.6065,0.6056,0.6050,0.5000]
# ---------------------------------------------------------------------------
import random as _random
import time as _time
import zlib as _zlib
import base64 as _b64

_E = _zlib.decompress(_b64.b64decode("".join(_HVH)))  # 169x169 hand-vs-hand equity *255
_RANKS = "23456789TJQKA"
_SUITS = "cdhs"


def _card(s):
    return _RANKS.index(s[0].upper()) * 4 + _SUITS.index(s[1].lower())


def _cls(a, b):
    r1, r2 = a >> 2, b >> 2
    if r1 == r2:
        return r1 * 14
    hi, lo = (r1, r2) if r1 > r2 else (r2, r1)
    return hi * 13 + lo if (a & 3) == (b & 3) else lo * 13 + hi


def _hvh(ca, cb):
    return _E[ca * 169 + cb] * (1.0 / 255.0)


# ---------------- fast 5..7 card evaluator ------------------------------------
_RK = [1 << (4 * (c >> 2)) for c in range(52)]
_SK = [1 << (4 * (c & 3)) for c in range(52)]
_RB = [1 << (c >> 2) for c in range(52)]


def _straight(m):
    for t in range(12, 3, -1):
        need = 0x1F << (t - 4)
        if m & need == need:
            return t
    if m & 0x100F == 0x100F:
        return 3
    return -1


def _topn(m, n):
    v = 0
    c = 0
    r = 12
    while r >= 0 and c < n:
        if m >> r & 1:
            v = v * 16 + r
            c += 1
        r -= 1
    while c < n:
        v *= 16
        c += 1
    return v


_STR = [_straight(m) for m in range(8192)]
_NS = {}


def _ns_value(acc):
    cnt = [(acc >> (4 * r)) & 15 for r in range(13)]
    rm = 0
    quad = -1
    trips = []
    pairs = []
    for r in range(12, -1, -1):
        k = cnt[r]
        if k:
            rm |= 1 << r
            if k == 4:
                quad = r
            elif k == 3:
                trips.append(r)
            elif k == 2:
                pairs.append(r)
    if quad >= 0:
        v = (7 << 20) | (quad << 4) | _topn(rm & ~(1 << quad), 1)
    elif trips and (len(trips) > 1 or pairs):
        p = trips[1] if len(trips) > 1 else -1
        if pairs and pairs[0] > p:
            p = pairs[0]
        v = (6 << 20) | (trips[0] << 4) | p
    else:
        st = _STR[rm]
        if st >= 0:
            v = (4 << 20) | st
        elif trips:
            v = (3 << 20) | (trips[0] << 8) | _topn(rm & ~(1 << trips[0]), 2)
        elif len(pairs) >= 2:
            v = (2 << 20) | (pairs[0] << 8) | (pairs[1] << 4) | _topn(rm & ~(1 << pairs[0]) & ~(1 << pairs[1]), 1)
        elif pairs:
            v = (1 << 20) | (pairs[0] << 12) | _topn(rm & ~(1 << pairs[0]), 3)
        else:
            v = _topn(rm, 5)
    _NS[acc] = v
    return v


def _eval(cards):
    """Value of the best 5-card hand among 5..7 cards (higher is better)."""
    acc = 0
    sacc = 0
    for c in cards:
        acc += _RK[c]
        sacc += _SK[c]
    v = _NS.get(acc)
    if v is None:
        v = _ns_value(acc)
    if (sacc + 0x3333) & 0x8888:
        for s in range(4):
            if (sacc >> (4 * s)) & 15 >= 5:
                m = 0
                for c in cards:
                    if c & 3 == s:
                        m |= _RB[c]
                st = _STR[m]
                fv = (8 << 20) | st if st >= 0 else (5 << 20) | _topn(m, 5)
                if fv > v:
                    v = fv
                break
    return v


# ---------------- the bot -----------------------------------------------------
class Bot:
    # tunables
    P_GREEDY, P_ZERO, P_UNIF = 0.55, 0.15, 0.30
    OPEN_BIG, OPEN_RAISE, OPEN_CALL, OPEN_SIZE = 0.70, 0.45, 0.37, 5
    BB_RAISE, TB_STRONG, TB_LIGHT, PF_MARGIN = 0.60, 0.72, 0.64, 0.02
    VBET, BIGBET, VBET_SIZE, BLUFF = 0.55, 0.75, 0.80, 0.18
    RAISE_V, RAISE_SEMI, CALL_MARGIN = 0.85, 0.75, 0.03
    ALPHA, BETA, CALLX = 0.9, 1.4, 0.5

    def __init__(self):
        self.rng = _random.Random(0xB0B)
        self.total_deals = None
        self.t0 = 0.0
        self.reset_stats()

    def reset_stats(self):
        # opponent tendencies within this half
        self.opp_bet_opp = 4.0   # postflop opportunities to bet/raise
        self.opp_bets = 1.6      # postflop bets/raises taken
        self.my_bets = 4.0       # my postflop bets/raises
        self.opp_folds = 1.6     # opp folds to them
        self.sd_seen = 0
        self.hand_log = None

    # ---- optional hooks ----
    def on_match_start(self, info):
        try:
            self.reset_stats()
            n = info.get("deals") or info.get("hands") or info.get("n_deals") if isinstance(info, dict) else None
            if isinstance(n, int) and n > 0:
                self.total_deals = n
        except Exception:
            pass

    def on_hand_start(self, hand):
        pass

    def on_hand_end(self, result):
        try:
            self._learn(result)
        except Exception:
            pass

    # ---- pick ----
    def pick(self, state):
        try:
            return self._pick(state)
        except Exception:
            try:
                mine = _card(state["hole"][0])
                mk = [_card(x) for x in state["market"]]
                return max(range(3), key=lambda i: _PS[_cls(mine, mk[i])])
            except Exception:
                return 0

    def _opp_pick_probs(self, h, mk):
        """P(opponent picks j | its private card h)."""
        s = [_PS[_cls(h, m)] for m in mk]
        g = max(range(3), key=lambda i: s[i])
        p = [self.P_UNIF / 3.0] * 3
        p[g] += self.P_GREEDY
        p[0] += self.P_ZERO
        return p

    def _pick(self, state):
        mine = _card(state["hole"][0])
        mk = [_card(x) for x in state["market"]]
        used = set(mk) | {mine}
        rest = [c for c in range(52) if c not in used]
        mr = mine >> 2
        ev = [0.0, 0.0, 0.0]
        my_cls = [_cls(mine, m) for m in mk]
        for h in rest:
            p = self._opp_pick_probs(h, mk)
            hc = [_cls(h, m) for m in mk]
            clash = _CL[mr * 13 + (h >> 2)]
            for i in range(3):
                v = 0.0
                for j in range(3):
                    if i == j:
                        v += p[j] * clash
                    else:
                        v += p[j] * _hvh(my_cls[i], hc[j])
                ev[i] += v
        return int(max(range(3), key=lambda i: ev[i]))

    # ---- act ----
    def act(self, state):
        self.t0 = _time.perf_counter()
        try:
            a = self._legalize(self._act(state), state)
            self._hist = state.get("history")
            self._last_act = (state.get("street"), a.get("action"))
            return a
        except Exception:
            return self._safe(state)

    def _safe(self, state):
        legal = state.get("legal", [])
        if "check" in legal:
            return {"action": "check"}
        if "call" in legal and state.get("to_call", 99) <= 2:
            return {"action": "call"}
        return {"action": "fold"} if "fold" in legal else {"action": legal[0] if legal else "fold"}

    def _legalize(self, a, state):
        legal = state.get("legal", [])
        act = a.get("action")
        if act == "raise":
            if "raise" not in legal:
                act = "call" if "call" in legal else "check"
            else:
                lo, hi = int(state["min_raise"]), int(state["max_raise"])
                amt = int(a.get("amount", lo))
                amt = max(lo, min(hi, amt))
                # avoid leaving a tiny stack behind: go all in
                if hi - amt < 0.25 * amt:
                    amt = hi
                return {"action": "raise", "amount": amt}
        if act == "fold" and "check" in legal:
            act = "check"
        if act == "check" and "check" not in legal:
            act = "fold"
        if act == "call" and "call" not in legal:
            act = "check" if "check" in legal else "fold"
        if act not in legal:
            return self._safe(state)
        return {"action": act}

    # time budget for this decision, in seconds
    def _budget(self, state):
        clock = state.get("clock_ms")
        hand = state.get("hand", 0) or 0
        if clock is None:
            return 0.008
        if self.total_deals is None and hand == 0 and clock > 500:
            self.total_deals = max(50, int((clock - 500) / 15))
        n = self.total_deals or 1000
        left = max(20, n - hand)
        per = (clock - 200.0) / (left * 9.0)
        return max(0.0004, min(0.012, per / 1000.0))

    # ---------- range construction ----------
    def _setup(self, state):
        hole = [_card(c) for c in state["hole"]]
        board = [_card(c) for c in state.get("board", [])]
        market_s = state.get("market") or []
        mk = [_card(c) for c in market_s]
        my_pick = state.get("my_pick")
        opp_pick = state.get("opp_pick")
        clash = bool(state.get("clash"))
        known = None
        if mk and opp_pick is not None and not clash and 0 <= opp_pick < len(mk):
            known = mk[opp_pick]
        dead = [c for c in mk if c not in hole and c != known]
        return hole, board, mk, known, dead, clash, my_pick, opp_pick

    def _private_weights(self, mk, cands, idx_picked):
        """Weight for opponent private card h given that it picked idx_picked."""
        if len(mk) != 3 or idx_picked is None:
            return {h: 1.0 for h in cands}
        return {h: self._opp_pick_probs(h, mk)[idx_picked] for h in cands}

    def _history(self, state):
        hist = state.get("history") or []
        out = {"preflop": [], "flop": [], "turn": [], "river": []}
        for e in hist:
            try:
                st, who, act = e[0], e[1], e[2]
                amt = e[3] if len(e) > 3 else 0
            except Exception:
                continue
            if st in out:
                out[st].append((who, act, amt))
        return out

    # ---------- equity ----------
    def _equity(self, state, hole, board, mk, known, dead, clash, opp_pick):
        hist = self._history(state)
        used = set(hole) | set(board) | set(dead) | set(mk)
        if known is not None:
            used.add(known)
        rest = [c for c in range(52) if c not in used]
        opp_pre_raises = sum(1 for w, a, _ in hist["preflop"] if w == "opp" and a == "raise")
        opp_pre_calls = sum(1 for w, a, _ in hist["preflop"] if w == "opp" and a == "call")
        beta = (self.BETA if opp_pre_raises >= 1 else 0.0) + (1.0 if opp_pre_raises >= 2 else 0.0)
        beta += 0.8 * self._af_trust() * (opp_pre_raises >= 3)
        if beta == 0 and opp_pre_calls:
            beta = 0.4
        beta *= self._af_trust()

        # candidate opponent hands with prior weights
        cands = []
        if known is not None:
            pw = self._private_weights(mk, rest, opp_pick)
            for u in rest:
                w = pw[u]
                cands.append((known, u, w))
        else:
            pw = self._private_weights(mk, rest, opp_pick) if (clash and mk) else None
            n = 0
            if board:
                n = 200 if len(board) == 5 else min(150, 40 + int(self._budget(state) * 12000))
            pool = rest
            if board:
                tries = 0
                while len(cands) < n and tries < 3 * n:
                    tries += 1
                    a, b = self.rng.sample(pool, 2)
                    w = 1.0
                    if pw is not None:
                        w = 0.5 * (pw[a] + pw[b])
                    cands.append((a, b, w))
        my_cls = _cls(hole[0], hole[1])

        if not board:
            if known is not None:
                num = den = 0.0
                for a, b, w in cands:
                    c = _cls(a, b)
                    if beta:
                        w *= _PS[c] ** beta
                    num += w * _hvh(my_cls, c)
                    den += w
                return num / den if den else 0.5
            # clash or no market: vs one weighted private card + random card
            if pw is None:
                if not beta:
                    return _PS[my_cls]
                pw = {h: 1.0 for h in rest}
            num = den = 0.0
            for h in rest:
                wh = pw[h]
                for u in rest[::3]:
                    if u == h:
                        continue
                    c = _cls(h, u)
                    w = wh * (_PS[c] ** beta if beta else 1.0)
                    num += w * _hvh(my_cls, c)
                    den += w
            return num / den if den else 0.5

        # postflop: per-candidate equity over runouts
        if beta:
            cands = [(a, b, w * _PS[_cls(a, b)] ** beta) for a, b, w in cands]
        need = 5 - len(board)
        budget = self._budget(state)
        deadline = self.t0 + budget
        restset = [c for c in rest]
        wins = [0.0] * len(cands)
        cnt = [0] * len(cands)
        if need == 0:
            runouts = [()]
        elif need == 1:
            runouts = [(c,) for c in restset]
            self.rng.shuffle(runouts)
        else:
            runouts = []
            for _ in range(200):
                x, y = self.rng.sample(restset, 2)
                runouts.append((x, y))
        ev = _eval
        done = 0
        min_ro = 6 if budget > 0.002 else 2
        for ro in runouts:
            full = board + list(ro)
            mv = ev(full + hole)
            for k, (a, b, w) in enumerate(cands):
                if a in ro or b in ro:
                    continue
                ov = ev(full + [a, b])
                wins[k] += 1.0 if mv > ov else (0.5 if mv == ov else 0.0)
                cnt[k] += 1
            done += 1
            if done >= min_ro and _time.perf_counter() > deadline:
                break
        eqs = [(wins[k] / cnt[k]) if cnt[k] else 0.5 for k in range(len(cands))]

        # reweight by opponent postflop actions
        trust = self._af_trust()
        street = state.get("street") or ("flop" if len(board) == 3 else "turn" if len(board) == 4 else "river")
        order = ["flop", "turn", "river"]
        alpha = 0.0
        calls = 0
        checks = 0
        for st in order:
            for w, a, amt in hist[st]:
                if w != "opp":
                    continue
                f = 1.0 if st == street else 0.6
                if a == "raise":
                    alpha += self.ALPHA * f
                elif a == "call":
                    calls += f
                elif a == "check":
                    checks += f
            if st == street:
                break
        alpha *= trust
        num = den = 0.0
        for k, (a, b, w) in enumerate(cands):
            e = eqs[k]
            s = 1.0 - e  # opponent's chance vs me
            if alpha:
                w *= (0.08 + s) ** alpha
            if calls:
                w *= (0.35 + s) ** (self.CALLX * calls)
            if checks:
                w *= (1.0 - 0.25 * s) ** checks
            num += w * e
            den += w
        return num / den if den else 0.5

    def _af_trust(self):
        """How much to believe opponent aggression (low vs maniacs)."""
        af = self.opp_bets / max(1.0, self.opp_bet_opp)
        if af > 0.6:
            return 0.35
        if af > 0.45:
            return 0.65
        if af < 0.2:
            return 1.3
        return 1.0

    def _fold_rate(self):
        return self.opp_folds / max(1.0, self.my_bets)

    # ---------- decision ----------
    def _act(self, state):
        legal = state["legal"]
        hole, board, mk, known, dead, clash, my_pick, opp_pick = self._setup(state)
        E = self._equity(state, hole, board, mk, known, dead, clash, opp_pick)
        self._last_E = E
        pot = state["pot"]
        to_call = state["to_call"]
        can_raise = "raise" in legal
        my_bet = state.get("my_street_bet", 0)
        opp_bet = state.get("opp_street_bet", 0)
        my_stack = state.get("my_stack", 100)
        opp_stack = state.get("opp_stack", 100)
        eff = min(my_stack + my_bet, opp_stack + opp_bet)  # chips that matter this street
        r = self.rng.random()

        def raise_to(t):
            return {"action": "raise", "amount": int(t)}

        if not board:
            button = bool(state.get("button"))
            if to_call == 1 and button and my_bet == 1:
                # first action as button
                if can_raise and E > self.OPEN_BIG:
                    return raise_to(8)
                if can_raise and E > self.OPEN_RAISE:
                    return raise_to(self.OPEN_SIZE)
                if E > self.OPEN_CALL:
                    return {"action": "call"}
                return {"action": "fold"}
            if to_call == 0:
                # big blind after a limp
                if can_raise and E > self.BB_RAISE:
                    return raise_to(8 if E < 0.72 else 10)
                return {"action": "check"}
            # facing a raise
            price = to_call / float(pot + to_call)
            if can_raise and E > self.TB_STRONG:
                if opp_bet >= 20 or E > 0.80 and opp_bet >= 12:
                    return raise_to(10 ** 6)  # shove
                return raise_to(opp_bet * 3)
            if can_raise and E > self.TB_LIGHT and opp_bet <= 12:
                return raise_to(opp_bet * 3)
            margin = self.PF_MARGIN if to_call <= 6 else self.PF_MARGIN + 0.03
            if E > price + margin:
                return {"action": "call"}
            return {"action": "fold"}

        # ---------------- postflop ----------------
        fr = self._fold_rate()
        if to_call == 0:
            if can_raise:
                if E > self.BIGBET:
                    size = pot * (1.0 if eff > 1.5 * pot else 2.0)
                    return raise_to(my_bet + max(2, size))
                if E > self.VBET:
                    return raise_to(my_bet + max(2, int(pot * self.VBET_SIZE)))
                # bluff / semi-bluff
                bluff_p = 0.0
                if E < 0.35:
                    bluff_p = self.BLUFF + 0.5 * max(0.0, fr - 0.35)
                    if len(board) == 5:
                        bluff_p *= 1.2
                if r < bluff_p:
                    return raise_to(my_bet + max(2, int(pot * 0.6)))
            return {"action": "check"}
        price = to_call / float(pot + to_call)
        if can_raise and E > self.RAISE_V:
            return raise_to(opp_bet + (pot + to_call))
        if can_raise and E > self.RAISE_SEMI and len(board) < 5:
            return raise_to(opp_bet + int(0.8 * (pot + to_call)))
        margin = self.CALL_MARGIN if len(board) < 5 else self.CALL_MARGIN - 0.01
        if E > price + margin:
            return {"action": "call"}
        return {"action": "fold"}

    # ---------- learning ----------
    def _learn(self, result):
        hist = getattr(self, "_hist", None) or []
        last = getattr(self, "_last_act", None)
        self._hist = None
        self._last_act = None
        for e in hist:
            try:
                st, who, act = e[0], e[1], e[2]
            except Exception:
                continue
            if st == "preflop":
                continue
            if who == "opp":
                self.opp_bet_opp += 1
                if act == "raise":
                    self.opp_bets += 1
            elif who == "me" and act == "raise":
                self.my_bets += 1
        if last and last[0] != "preflop" and last[1] == "raise":
            self.my_bets += 1
            if not result.get("showdown") and (result.get("delta") or 0) > 0:
                self.opp_folds += 1
        # history entries after my last bet that were opp folds are counted above

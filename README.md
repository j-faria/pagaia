<p align="center">
  <img src="https://raw.githubusercontent.com/j-faria/pagaia/refs/heads/main/docs/assets/logo.png"
       alt="Pagaia — Python tools for Gaia data"
       width="320">
</p>


### To install

```bash
pip install pagaia
```


> [!NOTE] 
>
> For obvious reasons, this package is currently under heavy development and
> new releases are frequently being published. Update often!


### To use

```python
from pagaia import DR4_4472832822427129472 as barnard

from pagaia.nss import DR3_1712614124767394816 as gaia3
```

or with aliases

```python
from pagaia import barnard  # built-in alias

import pagaia
pagaia.add_alias('my favorite star', 123456789)
from pagaia import my_favorite_star
```

or querying Simbad first to resolve target names

```python
from pagaia import HD10180
```

---

### What it does

This package is a simple wrapper around the Gaia archive and the many tables
(see [below](#my-favourite-table-is-missing)) available there:

```python
from pagaia       import DR4_4472832822427129472  # --> gaiadr4.gaia_source
from pagaia.nss   import DR4_4472832822427129472  # --> gaiadr4.nss_two_body_orbit
from pagaia.epoch import DR4_4472832822427129472  # --> gaiadr4.epoch_astrometry
from pagaia.rvs   import DR4_4472832822427129472  # --> gaiadr4.epoch_parameters_rvs_single
```

It is also possible to query more than one source ID simultaneously:

```python
from pagaia import query_many, query_many_nss, query_many_epoch
G = query_many([123, 456, 789])
```


---

### What's in a target?

```python
>>> from pagaia import gaia3

>>> gaia3.summary()
                  solution_id : 1636464728270176263
                  designation : Gaia DR4 1712614124767394816
                    source_id : 1712614124767394816
                              ⋮

>>> gaia3.columns

['solution_id',
 'source_id',
 'ref_epoch',
 ...
 'ra',
 'ra_error',
 'dec',
 'dec_error',
 'parallax',
 'parallax_error',
 ...
 'ruwe',
 'radial_velocity',
 'radial_velocity_error',
 ...
]
```

which can be accessed as

```python
>>> gaia3['ra']
np.float64(203.16332673930077)
```

or 

```python
>>> gaia3.val.ra, gaia3.err.ra
(np.float64(203.16332673930077), np.float32(0.011661524))
```

> [!TIP]
> Try typing `gaia3.val.[TAB]`   

Same for information from the NSS

```python
>>> from pagaia.nss import gaia3

>>> gaia3.columns

['solution_id',
 'source_id',
 'nss_solution_type',
 ...
 'a_thiele_innes',
 'a_thiele_innes_error',
 'b_thiele_innes',
 'b_thiele_innes_error',
 ...
 'period',
 't_periastron',
 'eccentricity',
 'inclination',
 ...
 'goodness_of_fit',
 'astrometric_jitter'
]
```

---

### binning epoch astrometry by transit

```python
from pagaia.epoch import DR4_1234

DR4_1234.bin(output_file='DR4_1234_gaia_bin.txt')
```

This uses the excellent
[`nsstools-dr4`](https://gitlab.obspm.fr/gaia/nsstools-dr4) package to bin the
data with a procedure compatible with the DR4 release.

---

### my favourite table is missing

If the table you're interested in is not yet implemented in `pagaia`, you can
create your own "api":

```py
from pagaia._resolve import TableSpec, make_api

query_one_nss_oavc_k1_a0, query_many_nss_oavc_k1_a0 = make_api(
    None, 
    {"DR4": TableSpec("gaiadr4.nss_orbital_alternative_validation_criteria_k1_a0")}
)

query_one_nss_oavc_k1_a0('DR4_1701943978599634816')
query_one_nss_oavc_k1_a0('HD12345') # example!
```

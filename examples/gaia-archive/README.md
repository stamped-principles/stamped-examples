# Gaia DR3 snapshots

These files contain observations from the European Space Agency mission Gaia, processed by the Gaia Data Processing and Analysis Consortium (ESA/Gaia/DPAC).
See ESA's [Gaia DR3 credit and citation instructions](https://gea.esac.esa.int/archive/documentation/GDR3/Miscellaneous/sec_credit_and_citation_instructions/) and [Gaia data licence](https://www.cosmos.esa.int/web/gaia-users/license).

- `gaia_nearby.csv` is the [original walkthrough's recorded parallax table](https://github.com/stamped-principles/stamped-examples/blob/3e89ae8df2ecfcab7b1d6effd5405c5f9d189d24/raw/gaia_nearby.csv).
- `gaia_uncertainties.csv` is the [extension's recorded response](https://github.com/stamped-principles/stamped-examples/blob/2e3c95feade4fbfd753c3a68efbf5fabc7c4417a/raw/gaia_uncertainties.csv) for the same 100 stars.
- `reference_distances.csv` selects `source_id` and `distance_gspphot` from those extension rows that have a GSP-Phot distance.
  Its 48 rows cover the original walkthrough's reference query.

The walkthroughs record these inputs alongside the acquisition code.
Each acquisition tries the live query first and compares its measurements to the matching snapshot.
If the archive refuses or cannot serve that query, the command reports the problem and uses the snapshot.

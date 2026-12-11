"""Client Marketing Report Builder.

Turn CSV exports from Google Ads, Meta Ads, GA4 and Google Search Console
into a white-label monthly client report (HTML / Markdown / JSON / CSV /
email draft).  Python standard library only; money is stored as integer
cents so totals never drift.
"""

__version__ = "1.0.0"
__all__ = ["__version__"]

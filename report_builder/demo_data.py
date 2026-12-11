"""Built-in demo data: a dental clinic, Oct + Nov 2026, three sources.

The numbers are deliberately round so anyone can hand-check the totals:
November paid spend $4,590.00, 172 conversions, $21,800 revenue,
ROAS 4.75x; October spend $3,910.00, 134 conversions (spend +17.4% MoM,
conversions +28.4% MoM).  GA4 sessions: 4,900 in November vs 4,300 in
October.  The same CSV text ships in examples/.
"""
from __future__ import annotations

DEMO_CLIENT = {
    "name": "Bright Smiles Dental",
    "agency": "Hasnaat Digital",
    "accent": "#0A1931",
    "currency": "USD",
}
DEMO_GOALS = {  # money in cents, as stored
    "target_cpa_cents": 3000,        # $30.00
    "target_roas": 4.0,
    "monthly_budget_cents": 500000,  # $5,000.00
    "leads_goal": 180,
}

GOOGLE_ADS_CSV = """\
Day,Campaign,Impr.,Clicks,Cost,Conversions,Conv. value
2026-10-01,Search - Dental Implants,10000,450,1500.00,45,6750.00
2026-10-01,Search - Teeth Whitening,7000,245,560.00,28,2800.00
2026-10-01,Display - Remarketing,18000,180,270.00,5,500.00
2026-11-01,Search - Dental Implants,12000,600,1800.00,60,9000.00
2026-11-01,Search - Teeth Whitening,8000,320,640.00,32,3200.00
2026-11-01,Display - Remarketing,20000,200,300.00,0,0.00
"""

META_ADS_CSV = """\
Reporting starts,Campaign name,Impressions,Link clicks,Amount spent,Results,Purchases conversion value
2026-10-01,Lead Gen - Implants,20000,360,900.00,36,4320.00
2026-10-01,Video Views - Clinic Tour,30000,270,360.00,0,0.00
2026-10-01,Retargeting - Website Visitors,8000,200,320.00,20,2400.00
2026-11-01,Lead Gen - Implants,25000,500,1000.00,50,6000.00
2026-11-01,Video Views - Clinic Tour,40000,400,400.00,0,0.00
2026-11-01,Retargeting - Website Visitors,10000,300,450.00,30,3600.00
"""

GA4_CSV = """\
Date,Session default channel group,Sessions,Key events,Total revenue
2026-10-01,Organic Search,2800,35,3500.00
2026-10-01,Direct,1000,18,1800.00
2026-10-01,Referral,500,5,500.00
2026-11-01,Organic Search,3200,48,4800.00
2026-11-01,Direct,1100,22,2200.00
2026-11-01,Referral,600,6,600.00
"""

SEARCH_CONSOLE_CSV = """\
Date,Query,Clicks,Impressions,CTR,Position
2026-10-01,dentist near me,820,14500,5.66%,3.2
2026-10-01,dental implants cost,410,9800,4.18%,4.1
2026-11-01,dentist near me,960,15800,6.08%,2.8
2026-11-01,dental implants cost,505,10400,4.86%,3.6
"""

DEMO_CSVS = {
    "google-ads.csv": GOOGLE_ADS_CSV,
    "meta-ads.csv": META_ADS_CSV,
    "ga4.csv": GA4_CSV,
    "search-console.csv": SEARCH_CONSOLE_CSV,
}

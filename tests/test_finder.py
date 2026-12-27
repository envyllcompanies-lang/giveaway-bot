import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sweeps import finder
cfg = json.load(open("config.json"))
RSS = """<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<item><title>Win a 2027 Ford Bronco Sweepstakes</title><link>https://sweetiessweeps.com/bronco/</link>
<category>Cars &amp; Vehicles</category><category>Daily Entries</category>
<description>ELIGIBILITY: US, 18+ END DATE: March 3, 2027 LIMIT: Daily Entry</description>
<content:encoded><![CDATA[<p><strong>Website:</strong> <a href="https://www.facebook.com/x">fb</a> <a href="https://brand.com/bronco-sweeps">Click Here to Enter</a> <a href="https://brand.com/rules">Official Rules</a></p>]]></content:encoded></item>
<item><title>Hormel $500 Visa Gift Card Giveaway</title><link>https://sweetiessweeps.com/hormel/</link>
<category>Cash &amp; Gift Cards</category><category>One Entry Per Person</category>
<description>ELIGIBILITY: US, 18+ END DATE: February 13, 2027 LIMIT: One Entry</description>
<content:encoded><![CDATA[<p>Website: <a href="http://ProteinFuelsAmerica.com">ProteinFuelsAmerica.com</a></p>]]></content:encoded></item>
<item><title>Photo Contest Win $1,000</title><link>https://sweetiessweeps.com/photo/</link>
<description>Upload a photo of your dog. LIMIT: One Entry</description></item>
<item><title>Win a Kitchen Mixer</title><link>https://sweetiessweeps.com/mixer/</link><description>LIMIT: Daily Entry</description></item>
</channel></rss>"""
items = finder.parse_rss(RSS)
for it in items:
    blob = " ".join([it["title"], it["description"], " ".join(it["categories"])])
    prize, why = finder.classify(blob, cfg)
    print(f"{it['title'][:40]:40} prize={prize} why={why} freq={finder.parse_frequency(blob,'single')} end={finder.parse_end_date(it['description'])} entry={finder.find_entry_url(it['content_html'], it['listing_url'])}")

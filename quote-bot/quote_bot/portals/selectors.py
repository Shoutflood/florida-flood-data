"""Every portal selector, in one place. A layout change on a portal is fixed here and nowhere else.

A spec is (kind, value). Kinds:
  placeholder  -> page.get_by_placeholder(value)
  label        -> page.get_by_label(value)
  role_button  -> page.get_by_role("button", name=value)
  role_tab     -> page.get_by_role("tab", name=value)
  role_radio   -> page.get_by_role("radio", name=value)
  role_option  -> page.get_by_role("option", name=value)
  text         -> page.get_by_text(value)
  css          -> page.locator(value)   (Playwright CSS, layout pseudo-classes allowed)
The strings below are the labels the brief recorded during the hand pilot (2026-12-14).
"""

ROCKET_URL = "https://v2.agentportal.rocketmga.com/"
NEPTUNE_HOME_URL = "https://neptuneflood.com/agent-hub/#/home"

ROCKET = {
    # step: enter_address
    "tab_residential_primary": ("role_tab", "Residential Primary"),
    "address_input": ("placeholder", "Enter Address, City, State, Zip"),
    "autocomplete_row": ("css", "[role='option'], [class*='autocomplete'] li, [class*='suggestion'], [class*='pac-item']"),
    "address_go": ("css", "button:right-of(input[placeholder*='Enter Address'])"),
    # step: wait_property_data
    "property_loading": ("text", "Pulling property data"),
    # step: client_info
    "first_name": ("label", "First Name"),
    "last_name": ("label", "Last Name"),
    "email": ("label", "Email"),
    "phone": ("label", "Phone"),
    # step: property_info (read back what the portal pre-filled)
    "year_built": ("label", "Year Built"),
    "square_footage": ("label", "Square Footage"),
    "construction_type": ("label", "Construction Type"),
    "stories": ("label", "Stories"),
    "garage": ("label", "Garage"),
    "foundation_slab": ("text", "Slab"),
    "stairs": ("label", "Stairs leading to front door"),
    # step: coverages
    "dwelling_limit": ("label", "Dwelling limit"),
    "contents_limit": ("label", "Contents limit"),
    "replacement_cost": ("label", "Dwelling replacement cost"),
    "deductible_dropdown": ("label", "Deductible"),
    "deductible_10000": ("text", "10,000"),
    # step: underwriting
    "no_for_all": ("text", '"No" for All'),
    # step: errors_zero / get_quotes
    "errors_counter": ("text", "Errors"),
    "get_quotes": ("role_button", "Get Quotes"),
    # step: read_results
    "results_container": ("css", "main, [class*='results'], [class*='quotes']"),
    "result_rows": ("css", "[class*='quote-row'], [class*='QuoteRow'], [class*='quote-card'], [class*='result-row'], [class*='carrier-row']"),
}

NEPTUNE = {
    # step: confirm_address / choose_product
    "map_ok": ("role_button", "OK"),
    "map_issue": ("text", "issues identifying this property"),  # vacant lot / unknown location: reject
    "one_home": ("text", "One Home"),
    # step: read_prefill (labels of the pre-filled fields)
    "year_built": ("label", "Year Built"),
    "flood_zone": ("label", "Flood Zone"),
    "square_feet": ("label", "Square Feet"),
    "stories": ("label", "Stories"),
    "occupancy": ("label", "Occupancy"),
    # step: set_fields
    "producer_name": ("label", "Producer Name"),
    "construction_masonry": ("label", "Masonry"),
    "construction_frame": ("label", "Wood Frame"),
    "contents_coverage": ("label", "Contents Coverage"),
    "deductible_10000": ("label", "10000"),
    "mobile_home_question": ("text", "Mobile home"),
    "mobile_home_no": ("text", "No"),
    "prior_losses_question": ("text", "Prior losses"),
    "prior_losses_no": ("text", "No"),
    # step: application
    "first_name": ("label", "First Name"),
    "last_name": ("label", "Last Name"),
    "email": ("label", "Email"),
    "phone": ("label", "Phone"),
    # step: read_price (the Bind button is only waited for, never pressed)
    "policy_cost": ("text", "Policy Cost"),
    "bind_button": ("role_button", "Bind"),
}

# URL fragments (start with / or #) match the page URL; words need two matches in the page text.
LOGIN_MARKERS = {
    "rocket": ["/login", "/signin", "/auth", "Sign In", "Log In", "Password", "Forgot password"],
    "neptune": ["#/login", "/login", "/auth", "Sign In", "Log In", "Password", "An Agent"],
}

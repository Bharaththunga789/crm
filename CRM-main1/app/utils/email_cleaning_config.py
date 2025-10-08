# app/utils/email_cleaning_config.py

EMAIL_CLEANING_PATTERNS = [
    r"CAUTION: External Mail.*?\n",        # External mail warnings
    r"On .*? wrote:.*",                    # Quoted reply headers
    r"From:.*?Sent:.*?To:.*?Subject:.*",   # Forwarded headers
]

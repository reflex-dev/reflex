Skip rate-limited workflow groups whose token bucket cannot cover a claim yet when selecting waiting groups, so quota-exhausted groups no longer starve groups with available quota behind them.

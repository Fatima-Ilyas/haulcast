"""Risk and recommendation rules from the brief. Pure functions, no I/O."""
LEVELS = ["Low", "Moderate", "High", "Severe", "No Travel"]

def classify(wind, rain, snow, load_lb):
    """Return 0..4: the worst of wind, rain, snow, then the load overrides."""
    w = 4 if wind >= 55 else 3 if wind >= 45 else 2 if wind >= 35 else 1 if wind >= 25 else 0
    r = 4 if rain > 1.0 else 3 if rain >= .5 else 2 if rain >= .25 else 1 if rain >= .1 else 0
    s = 4 if snow > 3.0 else 3 if snow >= 2 else 2 if snow >= 1 else 1 if snow >= .5 else 0
    if 45 <= wind < 55 and load_lb > 30000:
        w = 4
    if 35 <= wind < 45 and load_lb > 40000:
        w = 3
    return max(w, r, s)

def summarize(points, total_miles):
    """Each checkpoint covers the road halfway to its neighbours."""
    miles = [0.0] * 5
    for i, p in enumerate(points):
        start = (points[i - 1]["mile"] + p["mile"]) / 2 if i else 0
        end = (points[i + 1]["mile"] + p["mile"]) / 2 if i + 1 < len(points) else total_miles
        miles[p["risk"]] += end - start
    return {"risk_miles": [round(m, 1) for m in miles],
            "avg_risk": round(sum(i * m for i, m in enumerate(miles)) / max(total_miles, .1), 3)}

def rank_key(route):
    m = route["risk_miles"]
    # No Travel is worse than Severe, so it is compared first.
    return (m[4], m[3], m[2], route["avg_risk"], route["hours"])

def score(wind, rain, snow, load_lb):
    """Level plus a fraction showing how close it is to the next one."""
    level = classify(wind, rain, snow, load_lb)
    if level == 4:
        return 4
    def position(v, cuts):
        for i in range(4):
            if v < cuts[i + 1]:
                return i + (v - cuts[i]) / (cuts[i + 1] - cuts[i])
        return 4
    s = max(position(wind, [0, 25, 35, 45, 55]),
            position(rain, [0, .1, .25, .5, 1]),
            position(snow, [0, .5, 1, 2, 3]))
    return round(min(max(s, level), level + .99), 2)

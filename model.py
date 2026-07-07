import math


def mean(x):
    return sum(x) / len(x) if x else 0


def std(x):
    m = mean(x)
    return math.sqrt(sum((i - m) ** 2 for i in x) / len(x)) if x else 1


def zscore(series):
    m = mean(series)
    s = std(series)
    return [(x - m) / s if s != 0 else 0 for x in series]


def regime_model(data):

    unrate = data["unrate"]
    cpi = data["cpi"]
    curve = [a - b for a, b in zip(data["dgs10"], data["dgs2"])]
    hys = data["hys"]

    unrate_z = zscore(unrate)
    cpi_z = zscore(cpi)
    curve_z = zscore(curve)
    hys_z = zscore(hys)

    # take latest value
    i = -1

    growth = -0.5 * unrate_z[i]
    inflation = cpi_z[i]
    liquidity = -0.5 * hys_z[i] + 0.3 * curve_z[i]

    score = growth + inflation + liquidity

    prob = 1 / (1 + math.exp(-score))

    return {
        "score": score,
        "prob": prob
    }


def allocation(prob):

    long = min(1, max(0, 0.2 + 0.8 * prob))

    return {
        "short": max(0, 0.5 * (1 - long)),
        "mid": 0.5 * (1 - long),
        "long": long
    }
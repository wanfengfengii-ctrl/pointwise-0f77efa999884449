def clip_sample(sample, limit):
    return max(-limit, min(limit, sample))


def mix_contributions(contributions, limit):
    return clip_sample(sum(contributions), limit)

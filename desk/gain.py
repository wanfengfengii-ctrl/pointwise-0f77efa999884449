from radio_http import integer


def validate_gain(gain):
    return integer(gain, 'gain')


def apply_gain(sample, gain):
    return sample * gain

"""Evidence-based diagnostic groups for the remaining SMC model-distance ray."""
import numpy as np

GROUPS = ['likely_foreground_or_field', 'ambiguous_membership', 'unusable_joint_astrometry']


def classify(valid, foreground_parallax, foreground_cluster, smc_probability,
             smc_log_bayes_factor, explicit_nonstellar):
    """Partition without interpreting a gated 'no host' score as a measurement.

    The field component can contain background objects. A large field posterior
    alone is insufficient: the kinematic likelihood must favour it by >=10:1.
    """
    valid = np.asarray(valid, dtype=bool)
    field_evidence = ((smc_probability <= .05)
                      & (smc_log_bayes_factor <= -np.log(10)))
    likely_field = valid & (foreground_parallax | foreground_cluster
                            | field_evidence | explicit_nonstellar)
    group = np.full(len(valid), 1, dtype=np.uint8)
    group[likely_field] = 0
    group[~valid] = 2
    return group, field_evidence

from datetime import timedelta
from quantnet_controller.common.experimentdefinitions import AgentSequences, Experiment, Sequence


class QnodeEGPSeq(Sequence):
    name = "experiments/dds_output.py"
    class_name = "DdsOutput"
    duration = timedelta(microseconds=1000)
    dependency = []


class BSMnodeEGPSeq(Sequence):
    name = "experiments/dds_output.py"
    class_name = "DdsOutput"
    duration = timedelta(microseconds=2000)
    dependency = []


class QnodeSPGSeq(Sequence):
    name = "experiments/single_photon_generation.py"
    class_name = "SinglePhotonGeneration"
    duration = timedelta(microseconds=10000)
    dependency = []


class BSMStabilitySeq(Sequence):
    name = "BSM"
    class_name = "BSM"
    duration = timedelta(seconds=60)
    dependency = []


class LongLivedQnodeEGPSequence(AgentSequences):
    name = "Long-lived EGP sequence for QNode"
    node_type = "QNode"
    sequences = [QnodeEGPSeq]


class LongLivedBSMnodeEGPSequence(AgentSequences):
    name = "Long-lived EGP sequence for BSMNode"
    node_type = "BSMNode"
    sequences = [BSMnodeEGPSeq]


class LongLivedQnodeSPGSequence(AgentSequences):
    name = "Long-lived SPG sequence for QNode"
    node_type = "QNode"
    sequences = [QnodeSPGSeq]


class LongLivedQnodeBSMSequence(AgentSequences):
    name = "Long-lived BSM sequence for QNode"
    node_type = "QNode"
    sequences = [BSMStabilitySeq]


class LongLivedBSMnodeBSMSequence(AgentSequences):
    name = "Long-lived BSM sequence for BSMNode"
    node_type = "BSMNode"
    sequences = [BSMStabilitySeq]


class LongLivedEntanglement(Experiment):
    """Long-lived periodic-burst entanglement generation (exclusive node lock)."""

    name = "Long-Lived Entanglement"
    exp_type = "egp"
    supports_long_lived = True
    execution_mode = "periodic_burst"
    allow_interleaving = False
    default_on_out_of_spec = "pause"
    agent_sequences = [
        LongLivedQnodeEGPSequence,
        LongLivedQnodeEGPSequence,
        LongLivedBSMnodeEGPSequence,
    ]

    def get_sequence(self, agent_index):
        return self.agent_sequences[agent_index]

    @classmethod
    def evaluate_tick(cls, seq: int, agent_results: dict, params: dict) -> dict:
        return cls._extract_agent_metrics(
            agent_results, ("bell_pairs_generated", "fidelity", "heralding_rate_hz")
        )

    @classmethod
    def aggregate_tick(cls, prev_summary: dict, tick_doc: dict) -> dict:
        summary = super().aggregate_tick(prev_summary, tick_doc)
        m = summary.get("metrics", {})
        if "bell_pairs_generated" in m:
            summary["total_bell_pairs"] = int(m["bell_pairs_generated"]["sum"])
        if "fidelity" in m:
            summary["mean_fidelity"] = m["fidelity"]["mean"]
            summary["min_fidelity"] = m["fidelity"]["min"]
            summary["max_fidelity"] = m["fidelity"]["max"]
        if "heralding_rate_hz" in m:
            summary["mean_heralding_rate_hz"] = m["heralding_rate_hz"]["mean"]
        return summary


class LongLivedPhotonSource(Experiment):
    """Long-lived continuous-resident single-photon generation (exclusive node lock)."""

    name = "Long-Lived Photon Source"
    exp_type = "spg"
    supports_long_lived = True
    execution_mode = "continuous_resident"
    allow_interleaving = False
    default_on_out_of_spec = "pause"
    agent_sequences = [LongLivedQnodeSPGSequence, LongLivedQnodeSPGSequence]

    def get_sequence(self, agent_index):
        return self.agent_sequences[agent_index]

    @classmethod
    def evaluate_tick(cls, seq: int, agent_results: dict, params: dict) -> dict:
        return cls._extract_agent_metrics(
            agent_results,
            ("photon_attempts", "photons_detected", "collection_efficiency", "mean_count_rate_hz"),
        )

    @classmethod
    def aggregate_tick(cls, prev_summary: dict, tick_doc: dict) -> dict:
        summary = super().aggregate_tick(prev_summary, tick_doc)
        m = summary.get("metrics", {})
        attempts = m["photon_attempts"]["sum"] if "photon_attempts" in m else 0
        detected = m["photons_detected"]["sum"] if "photons_detected" in m else 0
        if "photon_attempts" in m:
            summary["total_photon_attempts"] = int(attempts)
        if "photons_detected" in m:
            summary["total_photons_detected"] = int(detected)
        if attempts > 0:
            summary["collection_efficiency"] = detected / attempts
        if "mean_count_rate_hz" in m:
            summary["mean_count_rate_hz"] = m["mean_count_rate_hz"]["mean"]
        return summary


class LongLivedSharedMonitor(LongLivedPhotonSource):
    """Single-node interleavable long-lived monitor explicitly allowing short experiments."""

    name = "Long-Lived Shared Monitor"
    execution_mode = "periodic_burst"
    allow_interleaving = True
    agent_sequences = [LongLivedQnodeSPGSequence]


class LongLivedSinglePhotonSource(LongLivedPhotonSource):
    """Single-node exclusive continuous-resident photon source."""

    name = "Long-Lived Single Photon Source"
    execution_mode = "continuous_resident"
    allow_interleaving = False
    agent_sequences = [LongLivedQnodeSPGSequence]


class LongLivedSharedResidentMonitor(LongLivedPhotonSource):
    """Single-node interleavable continuous-resident monitor allowing concurrent experiments."""

    name = "Long-Lived Shared Resident"
    execution_mode = "continuous_resident"
    allow_interleaving = True
    agent_sequences = [LongLivedQnodeSPGSequence]


class LongLivedBSMStability(Experiment):
    """Long-lived continuous-resident BSM visibility and coincidence monitor."""

    name = "Long-Lived BSM Stability"
    exp_type = "bsm"
    supports_long_lived = True
    execution_mode = "continuous_resident"
    allow_interleaving = False
    default_on_out_of_spec = "pause"
    agent_sequences = [
        LongLivedQnodeBSMSequence,
        LongLivedQnodeBSMSequence,
        LongLivedBSMnodeBSMSequence,
    ]

    def get_sequence(self, agent_index):
        return self.agent_sequences[agent_index]

    @classmethod
    def evaluate_tick(cls, seq: int, agent_results: dict, params: dict) -> dict:
        return cls._extract_agent_metrics(
            agent_results,
            ("psi_plus_counts", "psi_minus_counts", "total_coincidences", "coincidence_rate_hz", "visibility"),
        )

    @classmethod
    def aggregate_tick(cls, prev_summary: dict, tick_doc: dict) -> dict:
        summary = super().aggregate_tick(prev_summary, tick_doc)
        m = summary.get("metrics", {})
        if "psi_plus_counts" in m:
            summary["psi_plus_counts"] = int(m["psi_plus_counts"]["sum"])
        if "psi_minus_counts" in m:
            summary["psi_minus_counts"] = int(m["psi_minus_counts"]["sum"])
        if "total_coincidences" in m:
            summary["total_coincidences"] = int(m["total_coincidences"]["sum"])
        if "coincidence_rate_hz" in m:
            summary["mean_coincidence_rate_hz"] = m["coincidence_rate_hz"]["mean"]
        if "visibility" in m:
            summary["mean_visibility"] = m["visibility"]["mean"]
        return summary

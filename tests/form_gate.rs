use nightlight_runtime::{
    FormController, FormError, GateDecision, ResolutionProof, RuntimeSignals, assess,
};

fn stuck_runtime() -> RuntimeSignals {
    RuntimeSignals {
        goal: "Complete the model evaluation without changing scope".into(),
        last_verified_step: Some("G6_DRY_RUN".into()),
        darkness: vec!["Evaluation runner cannot locate the adapter".into()],
        last_failed_approach: Some("Repeated the same missing path".into()),
        context_available: false,
        next_step_available: false,
        verified_progress: false,
        consecutive_failures: 3,
    }
}

#[test]
fn runtime_handoff_opens_and_closes_a_bounded_form() {
    let signals = stuck_runtime();
    assert_eq!(
        assess(&signals).unwrap().decision,
        GateDecision::ActivateForm
    );

    let mut controller = FormController::new();
    let form = controller.open(&signals).unwrap().clone();
    assert_eq!(form.goal_lock, signals.goal);
    assert_eq!(form.action_budget, 1);

    controller
        .consume_action(&form.lease_id, &signals.goal)
        .unwrap();
    let closure = controller
        .close_with_proof(ResolutionProof {
            lease_id: form.lease_id,
            goal: signals.goal,
            evidence_ref: "test://adapter-path-resolved".into(),
            verified_progress: true,
            next_step_visible: true,
        })
        .unwrap();
    assert!(closure.directive.contains("FORMU KAPAT"));
}

#[test]
fn runtime_cannot_claim_success_without_proof() {
    let signals = stuck_runtime();
    let mut controller = FormController::new();
    let lease = controller.open(&signals).unwrap().lease_id.clone();
    let result = controller.close_with_proof(ResolutionProof {
        lease_id: lease,
        goal: signals.goal,
        evidence_ref: String::new(),
        verified_progress: true,
        next_step_visible: true,
    });
    assert_eq!(result, Err(FormError::MissingEvidence));
}

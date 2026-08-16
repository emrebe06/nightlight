use nightlight_runtime::{FormController, GateDecision, RuntimeSignals, assess};
use std::env;
use std::process::ExitCode;

fn usage() {
    eprintln!(
        "Usage:\n  nightlight-runtime assess <goal> <context:true|false> <next:true|false> \
         <progress:true|false> <failures:u32>\n  nightlight-runtime form <goal> <last-verified> \
         <darkness> <failed-approach>"
    );
}

fn parse_bool(value: &str) -> Result<bool, String> {
    match value {
        "true" => Ok(true),
        "false" => Ok(false),
        _ => Err(format!("expected true or false, got {value}")),
    }
}

fn assessment_signals(args: &[String]) -> Result<RuntimeSignals, String> {
    if args.len() != 7 {
        return Err("assess expects five arguments".into());
    }
    Ok(RuntimeSignals {
        goal: args[2].clone(),
        last_verified_step: None,
        darkness: Vec::new(),
        last_failed_approach: None,
        context_available: parse_bool(&args[3])?,
        next_step_available: parse_bool(&args[4])?,
        verified_progress: parse_bool(&args[5])?,
        consecutive_failures: args[6]
            .parse::<u32>()
            .map_err(|_| "failures must be u32".to_string())?,
    })
}

fn run(args: &[String]) -> Result<(), String> {
    match args.get(1).map(String::as_str) {
        Some("assess") => {
            let signals = assessment_signals(args)?;
            let result = assess(&signals).map_err(|error| error.to_string())?;
            println!("decision={:?}", result.decision);
            println!("progress={}", result.signals.progress);
            println!("stuck={}", result.signals.stuck);
            println!("xor_open={}", result.signals.xor_open);
            println!("explanation={}", result.explanation);
            Ok(())
        }
        Some("form") => {
            if args.len() != 6 {
                return Err("form expects four arguments".into());
            }
            let signals = RuntimeSignals {
                goal: args[2].clone(),
                last_verified_step: Some(args[3].clone()),
                darkness: vec![args[4].clone()],
                last_failed_approach: Some(args[5].clone()),
                context_available: true,
                next_step_available: false,
                verified_progress: false,
                consecutive_failures: 2,
            };
            let mut controller = FormController::new();
            let form = controller
                .open(&signals)
                .map_err(|error| error.to_string())?;
            println!("{}", form.invocation);
            println!("form={}", form.form_name);
            println!("lease={}", form.lease_id);
            println!("goal_lock={}", form.goal_lock);
            println!("motivation={}", form.motivation.message);
            println!("darkness={}", form.darkness.join(" | "));
            println!("action_budget={}", form.action_budget);
            for (index, instruction) in form.assignment.iter().enumerate() {
                println!("instruction_{}={}", index + 1, instruction);
            }
            Ok(())
        }
        _ => {
            usage();
            Err("unknown or missing command".into())
        }
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().collect();
    match run(&args) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("nightlight-runtime: {error}");
            if matches!(args.get(1).map(String::as_str), Some("assess")) {
                eprintln!("decision={:?}", GateDecision::ConflictLock);
            }
            ExitCode::from(2)
        }
    }
}

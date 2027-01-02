//! One job, and its copy opened and closed: cargo run --example whole -- POLICY. Says why when it was refused.

fn main() -> std::process::ExitCode {
    let policy = std::env::args_os().nth(1).expect("a policy");
    let nobody = nobody_client::Nobody::new(std::env::var_os("NOBODY").unwrap_or_else(|| "nobody".into()));
    let whole = || -> Result<String, nobody_client::Error> {
        let made = nobody.make(policy.as_ref())?;
        let verdict = nobody.verify(&made.proof)?;
        let machine = nobody.open(&made.proof)?;
        nobody.close(&machine.job)?;
        Ok(format!("{} released {} genuine {}", made.job, verdict.release, verdict.genuine))
    };
    match whole() {
        Ok(said) => println!("{said}"),
        Err(why) => {
            println!("{why}");
            return std::process::ExitCode::FAILURE;
        }
    }
    std::process::ExitCode::SUCCESS
}

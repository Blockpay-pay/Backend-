use soroban_sdk::{symbol_short, Address, Env, String};

// Emit event when a new payroll batch is created
pub fn emit_batch_created(
    env: &Env,
    employer: &Address,
    batch_id: u64,
    token: &Address,
    total_amount: i128,
    recipient_count: u32,
) {
    let topics = (symbol_short!("created"), employer.clone(), batch_id);
    let data = (token.clone(), total_amount, recipient_count);
    env.events().publish(topics, data);
}

// Emit event when a payroll batch is funded into contract escrow
pub fn emit_batch_funded(
    env: &Env,
    employer: &Address,
    batch_id: u64,
    token: &Address,
    total_amount: i128,
    funded_at: u64,
) {
    let topics = (symbol_short!("funded"), employer.clone(), batch_id);
    let data = (token.clone(), total_amount, funded_at);
    env.events().publish(topics, data);
}

// Emit event when a payroll batch is successfully executed to all recipients
pub fn emit_batch_executed(
    env: &Env,
    employer: &Address,
    batch_id: u64,
    token: &Address,
    total_amount: i128,
    executed_at: u64,
) {
    let topics = (symbol_short!("executed"), employer.clone(), batch_id);
    let data = (token.clone(), total_amount, executed_at);
    env.events().publish(topics, data);
}

// Emit event when a payroll batch is cancelled (with any escrow refund recorded)
pub fn emit_batch_cancelled(
    env: &Env,
    employer: &Address,
    batch_id: u64,
    refunded_amount: i128,
    cancelled_at: u64,
) {
    let topics = (symbol_short!("cancel"), employer.clone(), batch_id);
    let data = (refunded_amount, cancelled_at);
    env.events().publish(topics, data);
}

// Emit event when a direct single payment (e.g. contractor/freelancer settlement) is executed
pub fn emit_direct_payment(
    env: &Env,
    employer: &Address,
    recipient: &Address,
    token: &Address,
    amount: i128,
    memo: &String,
) {
    let topics = (symbol_short!("payment"), employer.clone(), recipient.clone());
    let data = (token.clone(), amount, memo.clone());
    env.events().publish(topics, data);
}

// Emit event when a specific invoice is settled on-chain
pub fn emit_invoice_paid(
    env: &Env,
    employer: &Address,
    recipient: &Address,
    invoice_id: u64,
    token: &Address,
    amount: i128,
    paid_at: u64,
) {
    let topics = (symbol_short!("invoice"), employer.clone(), recipient.clone());
    let data = (invoice_id, token.clone(), amount, paid_at);
    env.events().publish(topics, data);
}

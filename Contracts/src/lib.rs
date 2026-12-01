#![no_std]

mod datatypes;
mod events;

#[cfg(test)]
mod test;

use datatypes::{BatchStatus, DataKey, PayrollBatch, RecipientPayment};
use soroban_sdk::{contract, contractimpl, token, Address, Env, String, Vec};

const INSTANCE_BUMP_THRESHOLD: u32 = 50_000;
const INSTANCE_BUMP_EXTEND: u32 = 100_000;

const PERSISTENT_BUMP_THRESHOLD: u32 = 50_000;
const PERSISTENT_BUMP_EXTEND: u32 = 100_000;

const MAX_BATCH_RECIPIENTS: u32 = 100;

#[contract]
pub struct BlockPayContract;

#[contractimpl]
impl BlockPayContract {
    // Extend contract instance TTL to prevent state expiration
    fn extend_instance_ttl(env: &Env) {
        env.storage()
            .instance()
            .extend_ttl(INSTANCE_BUMP_THRESHOLD, INSTANCE_BUMP_EXTEND);
    }

    // Extend persistent entry TTL for a specific payroll batch
    fn extend_batch_ttl(env: &Env, batch_id: u64) {
        env.storage()
            .persistent()
            .extend_ttl(&DataKey::Batch(batch_id), PERSISTENT_BUMP_THRESHOLD, PERSISTENT_BUMP_EXTEND);
    }

    // Initialize the contract with an administrator address
    pub fn initialize(env: Env, admin: Address) {
        if env.storage().instance().has(&DataKey::Admin) {
            panic!("Contract is already initialized");
        }
        admin.require_auth();
        env.storage().instance().set(&DataKey::Admin, &admin);
        env.storage().instance().set(&DataKey::BatchCounter, &0u64);
        Self::extend_instance_ttl(&env);
    }

    fn internal_create_batch(
        env: &Env,
        employer: &Address,
        token: &Address,
        recipients: &Vec<RecipientPayment>,
        memo: &String,
    ) -> u64 {
        if recipients.is_empty() {
            panic!("Batch must contain at least one recipient");
        }

        let recipient_count = recipients.len();
        if recipient_count > MAX_BATCH_RECIPIENTS {
            panic!("Batch exceeds maximum allowed recipients (100)");
        }

        let mut total_amount: i128 = 0;

        // Validate recipient amounts and accumulate total
        for i in 0..recipient_count {
            let item = recipients.get(i).unwrap();
            if item.amount <= 0 {
                panic!("Recipient amount must be strictly greater than zero");
            }
            total_amount = total_amount
                .checked_add(item.amount)
                .expect("Total batch amount overflow");
        }

        // Increment batch counter
        let mut counter: u64 = env
            .storage()
            .instance()
            .get(&DataKey::BatchCounter)
            .unwrap_or(0);
        counter = counter.checked_add(1).expect("Batch counter overflow");
        env.storage().instance().set(&DataKey::BatchCounter, &counter);

        let batch_id = counter;
        let created_at = env.ledger().timestamp();

        let batch = PayrollBatch {
            id: batch_id,
            employer: employer.clone(),
            token: token.clone(),
            recipients: recipients.clone(),
            total_amount,
            memo: memo.clone(),
            status: BatchStatus::Created,
            created_at,
            funded_at: 0,
            executed_at: 0,
        };

        // Persist batch record and extend TTL
        env.storage().persistent().set(&DataKey::Batch(batch_id), &batch);
        Self::extend_batch_ttl(env, batch_id);
        Self::extend_instance_ttl(env);

        // Emit batch creation event
        events::emit_batch_created(
            env,
            employer,
            batch_id,
            token,
            total_amount,
            recipient_count,
        );

        batch_id
    }

    fn internal_fund_batch(env: &Env, employer: &Address, batch_id: u64) {
        let mut batch: PayrollBatch = match env
            .storage()
            .persistent()
            .get(&DataKey::Batch(batch_id))
        {
            Some(b) => b,
            None => panic!("Batch does not exist"),
        };

        if &batch.employer != employer {
            panic!("Caller is not authorized to fund this batch");
        }

        if batch.status != BatchStatus::Created {
            panic!("Batch is not in Created status");
        }

        // Deposit total batch amount from employer into contract escrow
        let contract_address = env.current_contract_address();
        let token_client = token::Client::new(env, &batch.token);
        token_client.transfer(employer, &contract_address, &batch.total_amount);

        let funded_at = env.ledger().timestamp();
        batch.status = BatchStatus::Funded;
        batch.funded_at = funded_at;

        env.storage().persistent().set(&DataKey::Batch(batch_id), &batch);
        Self::extend_batch_ttl(env, batch_id);
        Self::extend_instance_ttl(env);

        events::emit_batch_funded(
            env,
            employer,
            batch_id,
            &batch.token,
            batch.total_amount,
            funded_at,
        );
    }

    // Create a new multi-recipient payroll batch (without initial escrow funding)
    pub fn create_batch(
        env: Env,
        employer: Address,
        token: Address,
        recipients: Vec<RecipientPayment>,
        memo: String,
    ) -> u64 {
        employer.require_auth();
        Self::internal_create_batch(&env, &employer, &token, &recipients, &memo)
    }

    // Fund an existing payroll batch by depositing the total USDC into contract escrow
    pub fn fund_batch(env: Env, employer: Address, batch_id: u64) {
        employer.require_auth();
        Self::internal_fund_batch(&env, &employer, batch_id);
    }

    // Atomically create and fund a payroll batch in a single transaction
    pub fn create_and_fund_batch(
        env: Env,
        employer: Address,
        token: Address,
        recipients: Vec<RecipientPayment>,
        memo: String,
    ) -> u64 {
        employer.require_auth();
        let batch_id = Self::internal_create_batch(&env, &employer, &token, &recipients, &memo);
        Self::internal_fund_batch(&env, &employer, batch_id);
        batch_id
    }

    // Execute an approved payroll batch by dispersing tokens to all recipients
    // Supports both pre-funded contract escrow and direct authorized settlement
    pub fn execute_batch(env: Env, employer: Address, batch_id: u64) {
        employer.require_auth();

        let mut batch: PayrollBatch = match env
            .storage()
            .persistent()
            .get(&DataKey::Batch(batch_id))
        {
            Some(b) => b,
            None => panic!("Batch does not exist"),
        };

        if batch.employer != employer {
            panic!("Caller is not authorized to execute this batch");
        }

        if batch.status != BatchStatus::Created && batch.status != BatchStatus::Funded {
            panic!("Batch is not in Created or Funded status");
        }

        let token_client = token::Client::new(&env, &batch.token);
        let recipient_count = batch.recipients.len();

        if batch.status == BatchStatus::Funded {
            // Disperse directly from contract escrow
            let contract_address = env.current_contract_address();
            for i in 0..recipient_count {
                let item = batch.recipients.get(i).unwrap();
                token_client.transfer(&contract_address, &item.recipient, &item.amount);
            }
        } else {
            // Disperse directly from employer wallet
            for i in 0..recipient_count {
                let item = batch.recipients.get(i).unwrap();
                token_client.transfer(&employer, &item.recipient, &item.amount);
            }
        }

        // Update batch status and timestamp
        let executed_at = env.ledger().timestamp();
        batch.status = BatchStatus::Executed;
        batch.executed_at = executed_at;

        env.storage().persistent().set(&DataKey::Batch(batch_id), &batch);
        Self::extend_batch_ttl(&env, batch_id);
        Self::extend_instance_ttl(&env);

        // Emit execution event
        events::emit_batch_executed(
            &env,
            &employer,
            batch_id,
            &batch.token,
            batch.total_amount,
            executed_at,
        );
    }

    // Cancel a pending batch prior to execution, refunding escrow if funded
    pub fn cancel_batch(env: Env, employer: Address, batch_id: u64) {
        employer.require_auth();

        let mut batch: PayrollBatch = match env
            .storage()
            .persistent()
            .get(&DataKey::Batch(batch_id))
        {
            Some(b) => b,
            None => panic!("Batch does not exist"),
        };

        if batch.employer != employer {
            panic!("Caller is not authorized to cancel this batch");
        }

        if batch.status == BatchStatus::Executed {
            panic!("Cannot cancel an already executed batch");
        }

        if batch.status == BatchStatus::Cancelled {
            panic!("Batch is already cancelled");
        }

        let mut refunded_amount: i128 = 0;

        // If batch was funded into escrow, refund the total amount back to employer
        if batch.status == BatchStatus::Funded {
            let contract_address = env.current_contract_address();
            let token_client = token::Client::new(&env, &batch.token);
            token_client.transfer(&contract_address, &employer, &batch.total_amount);
            refunded_amount = batch.total_amount;
        }

        batch.status = BatchStatus::Cancelled;
        env.storage().persistent().set(&DataKey::Batch(batch_id), &batch);
        Self::extend_batch_ttl(&env, batch_id);
        Self::extend_instance_ttl(&env);

        let cancelled_at = env.ledger().timestamp();
        events::emit_batch_cancelled(&env, &employer, batch_id, refunded_amount, cancelled_at);
    }

    // Direct single settlement for one-off contractor or freelancer payouts
    pub fn direct_pay(
        env: Env,
        employer: Address,
        token: Address,
        recipient: Address,
        amount: i128,
        memo: String,
    ) {
        employer.require_auth();

        if amount <= 0 {
            panic!("Payment amount must be strictly greater than zero");
        }

        let token_client = token::Client::new(&env, &token);
        token_client.transfer(&employer, &recipient, &amount);

        events::emit_direct_payment(&env, &employer, &recipient, &token, amount, &memo);
        Self::extend_instance_ttl(&env);
    }

    // Dedicated invoice settlement with on-chain invoice ID and receipt event
    pub fn pay_invoice(
        env: Env,
        employer: Address,
        token: Address,
        recipient: Address,
        amount: i128,
        invoice_id: u64,
        memo: String,
    ) {
        employer.require_auth();

        if amount <= 0 {
            panic!("Payment amount must be strictly greater than zero");
        }

        let token_client = token::Client::new(&env, &token);
        token_client.transfer(&employer, &recipient, &amount);

        let paid_at = env.ledger().timestamp();
        events::emit_invoice_paid(&env, &employer, &recipient, invoice_id, &token, amount, paid_at);
        events::emit_direct_payment(&env, &employer, &recipient, &token, amount, &memo);
        Self::extend_instance_ttl(&env);
    }

    // Retrieve details for a specific batch by ID (refreshes TTL)
    pub fn get_batch(env: Env, batch_id: u64) -> Option<PayrollBatch> {
        let opt: Option<PayrollBatch> = env.storage().persistent().get(&DataKey::Batch(batch_id));
        if opt.is_some() {
            Self::extend_batch_ttl(&env, batch_id);
            Self::extend_instance_ttl(&env);
        }
        opt
    }

    // Paginated batch lookup for dashboard and transaction tracking
    pub fn get_batches(env: Env, start_id: u64, limit: u32) -> Vec<PayrollBatch> {
        Self::extend_instance_ttl(&env);
        let mut list = Vec::new(&env);
        let total = Self::get_batch_count(env.clone());
        if start_id == 0 || start_id > total || limit == 0 {
            return list;
        }

        let end_id = (start_id + limit as u64 - 1).min(total);
        for id in start_id..=end_id {
            if let Some(batch) = Self::get_batch(env.clone(), id) {
                list.push_back(batch);
            }
        }
        list
    }

    // Retrieve the total number of batches created
    pub fn get_batch_count(env: Env) -> u64 {
        Self::extend_instance_ttl(&env);
        env.storage()
            .instance()
            .get(&DataKey::BatchCounter)
            .unwrap_or(0)
    }

    // Retrieve the contract admin address
    pub fn get_admin(env: Env) -> Option<Address> {
        Self::extend_instance_ttl(&env);
        env.storage().instance().get(&DataKey::Admin)
    }

    // Update contract administrator
    pub fn set_admin(env: Env, current_admin: Address, new_admin: Address) {
        current_admin.require_auth();
        let stored_admin: Address = env
            .storage()
            .instance()
            .get(&DataKey::Admin)
            .expect("Contract is not initialized");

        if stored_admin != current_admin {
            panic!("Caller is not the current admin");
        }

        env.storage().instance().set(&DataKey::Admin, &new_admin);
        Self::extend_instance_ttl(&env);
    }
}

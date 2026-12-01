#![cfg(test)]

use super::*;
use datatypes::{BatchStatus, RecipientPayment};
use soroban_sdk::{
    testutils::{Address as _, Ledger as _},
    token, Address, Env, String, Vec,
};

// Helper function to setup contract and mock token
fn setup_test<'a>(
    env: &'a Env,
) -> (
    BlockPayContractClient<'a>,
    Address,
    token::Client<'a>,
    token::StellarAssetClient<'a>,
    Address,
    Address,
) {
    env.ledger().with_mut(|li| {
        li.timestamp = 1700000000;
    });

    let admin = Address::generate(env);
    let employer = Address::generate(env);

    // Register BlockPay contract
    let contract_id = env.register(BlockPayContract, ());
    let client = BlockPayContractClient::new(env, &contract_id);

    // Register mock token (simulating Testnet USDC)
    let token_admin = Address::generate(env);
    let token_contract = env.register_stellar_asset_contract_v2(token_admin.clone());
    let token_client = token::Client::new(env, &token_contract.address());
    let token_admin_client = token::StellarAssetClient::new(env, &token_contract.address());

    // Initialize BlockPay contract
    client.initialize(&admin);

    (client, employer, token_client, token_admin_client, token_contract.address(), admin)
}

#[test]
fn test_initialize() {
    let env = Env::default();
    env.mock_all_auths();

    let admin = Address::generate(&env);
    let contract_id = env.register(BlockPayContract, ());
    let client = BlockPayContractClient::new(&env, &contract_id);

    client.initialize(&admin);
    assert_eq!(client.get_admin(), Some(admin));
    assert_eq!(client.get_batch_count(), 0);
}

#[test]
#[should_panic(expected = "Contract is already initialized")]
fn test_double_initialize_panics() {
    let env = Env::default();
    env.mock_all_auths();

    let admin = Address::generate(&env);
    let contract_id = env.register(BlockPayContract, ());
    let client = BlockPayContractClient::new(&env, &contract_id);

    client.initialize(&admin);
    client.initialize(&admin);
}

#[test]
fn test_create_and_execute_payroll_batch_direct() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, token_client, token_admin_client, token_address, _) = setup_test(&env);

    let recipient_1 = Address::generate(&env);
    let recipient_2 = Address::generate(&env);
    let recipient_3 = Address::generate(&env);

    let amount_1: i128 = 1_500_0000000; // 1,500 USDC
    let amount_2: i128 = 2_200_0000000; // 2,200 USDC
    let amount_3: i128 = 800_0000000;   // 800 USDC
    let total_expected = amount_1 + amount_2 + amount_3;

    // Mint USDC to employer
    token_admin_client.mint(&employer, &total_expected);
    assert_eq!(token_client.balance(&employer), total_expected);

    // Prepare recipients vector
    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient: recipient_1.clone(),
        amount: amount_1,
    });
    recipients.push_back(RecipientPayment {
        recipient: recipient_2.clone(),
        amount: amount_2,
    });
    recipients.push_back(RecipientPayment {
        recipient: recipient_3.clone(),
        amount: amount_3,
    });

    let memo = String::from_str(&env, "Oct 2026 Direct Payroll");

    // Create payroll batch
    let batch_id = client.create_batch(&employer, &token_address, &recipients, &memo);
    assert_eq!(batch_id, 1);
    assert_eq!(client.get_batch_count(), 1);

    // Verify stored batch details
    let batch = client.get_batch(&batch_id).unwrap();
    assert_eq!(batch.id, 1);
    assert_eq!(batch.employer, employer);
    assert_eq!(batch.total_amount, total_expected);
    assert_eq!(batch.status, BatchStatus::Created);

    // Execute the batch directly
    client.execute_batch(&employer, &batch_id);

    // Verify token distribution
    assert_eq!(token_client.balance(&employer), 0);
    assert_eq!(token_client.balance(&recipient_1), amount_1);
    assert_eq!(token_client.balance(&recipient_2), amount_2);
    assert_eq!(token_client.balance(&recipient_3), amount_3);

    // Verify updated batch status
    let executed_batch = client.get_batch(&batch_id).unwrap();
    assert_eq!(executed_batch.status, BatchStatus::Executed);
    assert!(executed_batch.executed_at > 0);
}

#[test]
fn test_fund_and_execute_payroll_batch_escrow() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, token_client, token_admin_client, token_address, _) = setup_test(&env);

    let recipient_1 = Address::generate(&env);
    let recipient_2 = Address::generate(&env);

    let amount_1: i128 = 3_000_0000000; // 3,000 USDC
    let amount_2: i128 = 2_000_0000000; // 2,000 USDC
    let total_expected = amount_1 + amount_2;

    token_admin_client.mint(&employer, &total_expected);

    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient: recipient_1.clone(),
        amount: amount_1,
    });
    recipients.push_back(RecipientPayment {
        recipient: recipient_2.clone(),
        amount: amount_2,
    });

    let memo = String::from_str(&env, "Nov 2026 Escrow Payroll");

    // 1. Create batch
    let batch_id = client.create_batch(&employer, &token_address, &recipients, &memo);
    assert_eq!(batch_id, 1);

    // 2. Fund batch into contract escrow
    client.fund_batch(&employer, &batch_id);

    let funded_batch = client.get_batch(&batch_id).unwrap();
    assert_eq!(funded_batch.status, BatchStatus::Funded);
    assert!(funded_batch.funded_at > 0);
    assert_eq!(token_client.balance(&employer), 0);
    assert_eq!(token_client.balance(&client.address), total_expected);

    // 3. Execute batch from escrow
    client.execute_batch(&employer, &batch_id);

    assert_eq!(token_client.balance(&client.address), 0);
    assert_eq!(token_client.balance(&recipient_1), amount_1);
    assert_eq!(token_client.balance(&recipient_2), amount_2);

    let executed_batch = client.get_batch(&batch_id).unwrap();
    assert_eq!(executed_batch.status, BatchStatus::Executed);
    assert!(executed_batch.executed_at > 0);
}

#[test]
fn test_create_and_fund_batch_atomic() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, token_client, token_admin_client, token_address, _) = setup_test(&env);
    let recipient = Address::generate(&env);
    let amount: i128 = 1_000_0000000;

    token_admin_client.mint(&employer, &amount);

    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient: recipient.clone(),
        amount,
    });

    let memo = String::from_str(&env, "Atomic Batch");
    let batch_id = client.create_and_fund_batch(&employer, &token_address, &recipients, &memo);

    let batch = client.get_batch(&batch_id).unwrap();
    assert_eq!(batch.status, BatchStatus::Funded);
    assert_eq!(token_client.balance(&client.address), amount);
    assert_eq!(token_client.balance(&employer), 0);

    // Execute
    client.execute_batch(&employer, &batch_id);
    assert_eq!(token_client.balance(&recipient), amount);
    assert_eq!(token_client.balance(&client.address), 0);
}

#[test]
fn test_fund_batch_and_cancel_refund() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, token_client, token_admin_client, token_address, _) = setup_test(&env);
    let recipient = Address::generate(&env);
    let amount: i128 = 500_0000000;

    token_admin_client.mint(&employer, &amount);

    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient,
        amount,
    });

    let memo = String::from_str(&env, "Refund Test");
    let batch_id = client.create_batch(&employer, &token_address, &recipients, &memo);

    // Fund into escrow
    client.fund_batch(&employer, &batch_id);
    assert_eq!(token_client.balance(&employer), 0);
    assert_eq!(token_client.balance(&client.address), amount);

    // Cancel batch - should refund escrow to employer
    client.cancel_batch(&employer, &batch_id);
    let batch = client.get_batch(&batch_id).unwrap();
    assert_eq!(batch.status, BatchStatus::Cancelled);

    // Verify full refund returned to employer
    assert_eq!(token_client.balance(&employer), amount);
    assert_eq!(token_client.balance(&client.address), 0);
}

#[test]
fn test_cancel_unfunded_batch() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, _, _, token_address, _) = setup_test(&env);
    let recipient = Address::generate(&env);

    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient,
        amount: 500_0000000,
    });

    let memo = String::from_str(&env, "Test Cancel Unfunded");
    let batch_id = client.create_batch(&employer, &token_address, &recipients, &memo);

    client.cancel_batch(&employer, &batch_id);
    let batch = client.get_batch(&batch_id).unwrap();
    assert_eq!(batch.status, BatchStatus::Cancelled);
}

#[test]
fn test_direct_single_payment() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, token_client, token_admin_client, token_address, _) = setup_test(&env);
    let recipient = Address::generate(&env);
    let payment_amount: i128 = 750_0000000;

    token_admin_client.mint(&employer, &payment_amount);
    let memo = String::from_str(&env, "Contractor #101");

    client.direct_pay(&employer, &token_address, &recipient, &payment_amount, &memo);

    assert_eq!(token_client.balance(&employer), 0);
    assert_eq!(token_client.balance(&recipient), payment_amount);
}

#[test]
fn test_pay_invoice() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, token_client, token_admin_client, token_address, _) = setup_test(&env);
    let recipient = Address::generate(&env);
    let payment_amount: i128 = 1_250_0000000; // 1,250 USDC
    let invoice_id: u64 = 42;

    token_admin_client.mint(&employer, &payment_amount);
    let memo = String::from_str(&env, "Invoice #INV-2026-042");

    client.pay_invoice(
        &employer,
        &token_address,
        &recipient,
        &payment_amount,
        &invoice_id,
        &memo,
    );

    assert_eq!(token_client.balance(&employer), 0);
    assert_eq!(token_client.balance(&recipient), payment_amount);
}

#[test]
fn test_get_batches_pagination() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, _, _, token_address, _) = setup_test(&env);
    let recipient = Address::generate(&env);

    for i in 1..=5 {
        let mut recipients = Vec::new(&env);
        recipients.push_back(RecipientPayment {
            recipient: recipient.clone(),
            amount: (i as i128) * 100_0000000,
        });
        let memo = String::from_str(&env, "Batch");
        client.create_batch(&employer, &token_address, &recipients, &memo);
    }

    assert_eq!(client.get_batch_count(), 5);

    // Page 1: items 1..=3
    let page_1 = client.get_batches(&1, &3);
    assert_eq!(page_1.len(), 3);
    assert_eq!(page_1.get(0).unwrap().id, 1);
    assert_eq!(page_1.get(2).unwrap().id, 3);

    // Page 2: items 4..=5
    let page_2 = client.get_batches(&4, &3);
    assert_eq!(page_2.len(), 2);
    assert_eq!(page_2.get(0).unwrap().id, 4);
    assert_eq!(page_2.get(1).unwrap().id, 5);
}

#[test]
fn test_set_admin() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, _, _, _, _, admin) = setup_test(&env);
    let new_admin = Address::generate(&env);

    client.set_admin(&admin, &new_admin);
    assert_eq!(client.get_admin(), Some(new_admin));
}

#[test]
#[should_panic(expected = "Caller is not the current admin")]
fn test_set_admin_unauthorized_panics() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, _, _, _, _) = setup_test(&env);
    let new_admin = Address::generate(&env);

    // Calling with employer instead of current admin
    client.set_admin(&employer, &new_admin);
}

#[test]
#[should_panic(expected = "Batch must contain at least one recipient")]
fn test_empty_recipients_panics() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, _, _, token_address, _) = setup_test(&env);
    let empty_recipients = Vec::new(&env);
    let memo = String::from_str(&env, "Empty Batch");

    client.create_batch(&employer, &token_address, &empty_recipients, &memo);
}

#[test]
#[should_panic(expected = "Recipient amount must be strictly greater than zero")]
fn test_zero_amount_panics() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, _, _, token_address, _) = setup_test(&env);
    let recipient = Address::generate(&env);

    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient,
        amount: 0,
    });
    let memo = String::from_str(&env, "Zero Amount");

    client.create_batch(&employer, &token_address, &recipients, &memo);
}

#[test]
#[should_panic(expected = "Batch is not in Created or Funded status")]
fn test_double_execution_panics() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, _, token_admin_client, token_address, _) = setup_test(&env);
    let recipient = Address::generate(&env);
    let amount: i128 = 100_0000000;

    token_admin_client.mint(&employer, &(amount * 2));

    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient,
        amount,
    });
    let memo = String::from_str(&env, "Double Execution Test");
    let batch_id = client.create_batch(&employer, &token_address, &recipients, &memo);

    client.execute_batch(&employer, &batch_id);
    // Second execution should panic
    client.execute_batch(&employer, &batch_id);
}

#[test]
#[should_panic(expected = "Cannot cancel an already executed batch")]
fn test_cancel_executed_batch_panics() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, _, token_admin_client, token_address, _) = setup_test(&env);
    let recipient = Address::generate(&env);
    let amount: i128 = 100_0000000;

    token_admin_client.mint(&employer, &amount);

    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient,
        amount,
    });
    let memo = String::from_str(&env, "Cancel Executed");
    let batch_id = client.create_batch(&employer, &token_address, &recipients, &memo);

    client.execute_batch(&employer, &batch_id);
    client.cancel_batch(&employer, &batch_id);
}

#[test]
#[should_panic(expected = "Caller is not authorized to execute this batch")]
fn test_unauthorized_execution_panics() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, _, _, token_address, _) = setup_test(&env);
    let attacker = Address::generate(&env);
    let recipient = Address::generate(&env);

    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient,
        amount: 100_0000000,
    });
    let memo = String::from_str(&env, "Auth Test");
    let batch_id = client.create_batch(&employer, &token_address, &recipients, &memo);

    client.execute_batch(&attacker, &batch_id);
}

#[test]
#[should_panic(expected = "Caller is not authorized to fund this batch")]
fn test_unauthorized_fund_panics() {
    let env = Env::default();
    env.mock_all_auths();

    let (client, employer, _, _, token_address, _) = setup_test(&env);
    let attacker = Address::generate(&env);
    let recipient = Address::generate(&env);

    let mut recipients = Vec::new(&env);
    recipients.push_back(RecipientPayment {
        recipient,
        amount: 100_0000000,
    });
    let memo = String::from_str(&env, "Auth Test");
    let batch_id = client.create_batch(&employer, &token_address, &recipients, &memo);

    client.fund_batch(&attacker, &batch_id);
}

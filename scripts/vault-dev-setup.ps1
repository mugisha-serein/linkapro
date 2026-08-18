$env:VAULT_ADDR = "http://127.0.0.1:8200"

vault secrets enable transit
vault write -f transit/keys/linkapro-encryption-kek

vault auth enable approle
vault policy write linkapro-encryption deploy/vault/policies/linkapro-encryption.hcl
vault write auth/approle/role/linkapro-encryption-app `
    token_policies="linkapro-encryption" `
    token_ttl=1h `
    token_max_ttl=4h

vault read auth/approle/role/linkapro-encryption-app/role-id
vault write -f auth/approle/role/linkapro-encryption-app/secret-id

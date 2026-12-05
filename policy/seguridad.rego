package main

import rego.v1

deny contains msg if {
	some r in input.resource_changes
	r.type == "azurerm_storage_account"
	r.change.after.min_tls_version != "TLS1_2"
	msg := sprintf("%s: TLS mínimo 1.2", [r.address])
}

deny contains msg if {
	some r in input.resource_changes
	r.type == "azurerm_cosmosdb_account"
	r.change.after.local_authentication_disabled != true
	msg := sprintf("%s: Cosmos DB sin llaves locales (solo identidad)", [r.address])
}

deny contains msg if {
	some r in input.resource_changes
	r.type == "aws_api_gateway_method"
	r.change.after.http_method != "OPTIONS"
	r.change.after.api_key_required != true
	msg := sprintf("%s: API key obligatoria", [r.address])
}

package main

import rego.v1

deny contains msg if {
	some r in input.resource_changes
	r.type == "azurerm_servicebus_namespace"
	r.change.after.sku != "Standard"
	msg := sprintf("%s: en el MVP solo Service Bus Standard", [r.address])
}

deny contains msg if {
	some r in input.resource_changes
	r.type == "azurerm_api_management"
	not startswith(r.change.after.sku_name, "Consumption")
	msg := sprintf("%s: en el MVP solo API Management Consumption", [r.address])
}

deny contains msg if {
	some r in input.resource_changes
	r.type == "azurerm_cosmosdb_account"
	not "EnableServerless" in {c.name | some c in r.change.after.capabilities}
	msg := sprintf("%s: Cosmos DB debe ser serverless", [r.address])
}

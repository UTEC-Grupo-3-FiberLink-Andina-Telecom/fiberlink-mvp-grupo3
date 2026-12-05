package main

import rego.v1

test_sb_premium_rechazado if {
	count(deny) > 0 with input as {"resource_changes": [{
		"address": "x", "type": "azurerm_servicebus_namespace",
		"change": {"actions": ["create"], "after": {"sku": "Premium", "location": "eastus2", "tags": {"proyecto": "f", "entorno": "m", "owner": "g"}}},
	}]}
}

test_metodo_sin_api_key_rechazado if {
	count(deny) > 0 with input as {"resource_changes": [{
		"address": "m", "type": "aws_api_gateway_method",
		"change": {"actions": ["create"], "after": {"http_method": "ANY", "api_key_required": false}},
	}]}
}

test_recurso_correcto_aceptado if {
	count(deny) == 0 with input as {"resource_changes": [{
		"address": "ok", "type": "azurerm_servicebus_namespace",
		"change": {"actions": ["create"], "after": {"sku": "Standard", "location": "eastus2", "tags": {"proyecto": "f", "entorno": "m", "owner": "g"}}},
	}]}
}

test_sin_etiquetas_rechazado if {
	count(deny) > 0 with input as {"resource_changes": [{
		"address": "t", "type": "azurerm_servicebus_namespace",
		"change": {"actions": ["create"], "after": {"sku": "Standard", "location": "eastus2", "tags": {"proyecto": "f"}}},
	}]}
}

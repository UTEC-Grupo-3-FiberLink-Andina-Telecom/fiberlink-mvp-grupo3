package main

import rego.v1

regiones_permitidas := {"eastus2"}

deny contains msg if {
	some r in input.resource_changes
	startswith(r.type, "azurerm_")
	some a in r.change.actions
	a == "create"
	loc := r.change.after.location
	is_string(loc)
	not lower(replace(loc, " ", "")) in regiones_permitidas
	msg := sprintf("%s en región no permitida: %s", [r.address, loc])
}

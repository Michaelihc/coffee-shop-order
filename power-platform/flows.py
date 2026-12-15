"""Power Automate flow definitions for the Coffee Shop app.

Each function returns a workflow definition. `build.py` wraps them in importable packages and
`tests/` runs the same definitions against an in-memory SharePoint.

The flows are the security boundary. Students have no access to the SharePoint lists, so every
rule (who is calling, prices, limits, stock) is checked here and never trusted from the app.
"""

TIME_ZONE = "China Standard Time"
SLOT_COUNT = 20
CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
PLAIN = "application/json;odata=nometadata"
WITH_ETAG = "application/json;odata=minimalmetadata"
ANY_END = ("Succeeded", "Failed", "Skipped", "TimedOut")

LISTS = {
    "CoffeeMenu": [
        '<Field Type="Text" Name="Category" DisplayName="Category" Required="TRUE"/>',
        '<Field Type="Text" Name="Details" DisplayName="Details"/>',
        '<Field Type="Number" Name="Price" DisplayName="Price" Min="0" Decimals="2" Required="TRUE"/>',
        '<Field Type="Boolean" Name="MadeToOrder" DisplayName="MadeToOrder"><Default>0</Default></Field>',
        '<Field Type="Number" Name="Stock" DisplayName="Stock" Min="0" Decimals="0"/>',
        '<Field Type="Boolean" Name="Available" DisplayName="Available"><Default>1</Default></Field>',
        '<Field Type="Number" Name="SortOrder" DisplayName="SortOrder" Decimals="0"/>',
    ],
    "CoffeeWindows": [
        '<Field Type="Text" Name="StartsAt" DisplayName="StartsAt" Required="TRUE"/>',
        '<Field Type="Text" Name="EndsAt" DisplayName="EndsAt" Required="TRUE"/>',
        '<Field Type="Number" Name="Cap" DisplayName="Cap" Min="0" Decimals="0" Required="TRUE"/>',
        '<Field Type="Boolean" Name="Active" DisplayName="Active"><Default>1</Default></Field>',
        '<Field Type="Number" Name="SortOrder" DisplayName="SortOrder" Decimals="0"/>',
    ],
    "CoffeeSettings": ['<Field Type="Number" Name="Amount" DisplayName="Amount" Required="TRUE"/>'],
    "CoffeeStaff": ['<Field Type="Text" Name="Email" DisplayName="Email" Required="TRUE"/>'],
    "CoffeeOrders": [
        '<Field Type="Text" Name="BusinessDate" DisplayName="BusinessDate" Indexed="TRUE"/>',
        '<Field Type="Text" Name="StudentEmail" DisplayName="StudentEmail" Indexed="TRUE"/>',
        '<Field Type="Text" Name="Status" DisplayName="Status" Indexed="TRUE"/>',
        '<Field Type="Text" Name="StudentName" DisplayName="StudentName"/>',
        '<Field Type="Number" Name="WindowId" DisplayName="WindowId" Decimals="0"/>',
        '<Field Type="Text" Name="WindowName" DisplayName="WindowName"/>',
        '<Field Type="Text" Name="Payment" DisplayName="Payment"/>',
        '<Field Type="Note" Name="ItemsText" DisplayName="ItemsText" RichText="FALSE"/>',
        '<Field Type="Note" Name="ItemsJson" DisplayName="ItemsJson" RichText="FALSE"/>',
        '<Field Type="Number" Name="TotalCents" DisplayName="TotalCents" Decimals="0"/>',
        '<Field Type="Number" Name="MadeToOrderQty" DisplayName="MadeToOrderQty" Decimals="0"/>',
        '<Field Type="Text" Name="PickupCode" DisplayName="PickupCode"/>',
        '<Field Type="Number" Name="Slot" DisplayName="Slot" Decimals="0"/>',
        '<Field Type="Note" Name="Notes" DisplayName="Notes" RichText="FALSE"/>',
        '<Field Type="Text" Name="CancelReason" DisplayName="CancelReason"/>',
        '<Field Type="Note" Name="CancelNote" DisplayName="CancelNote" RichText="FALSE"/>',
    ],
}


def _menu(title, category, details, price, made, stock, order):
    return {"Title": title, "Category": category, "Details": details, "Price": price,
            "MadeToOrder": made, "Stock": stock, "Available": True, "SortOrder": order}


SEED = {
    "CoffeeMenu": [
        _menu("Latte", "Coffee", "Freshly made latte", 3.5, True, None, 1),
        _menu("Cappuccino", "Coffee", "Classic cappuccino", 3.5, True, None, 2),
        _menu("Americano", "Coffee", "Long black coffee", 3, True, None, 3),
        _menu("Hot Chocolate", "Coffee", "Rich hot chocolate", 3, True, None, 4),
        _menu("Water Bottle", "Cold Drinks", "Still water 500ml", 1.5, False, 30, 5),
        _menu("Orange Juice", "Cold Drinks", "Fresh orange juice", 2.5, False, 15, 6),
        _menu("Apple Juice", "Cold Drinks", "Apple juice box", 2, False, 15, 7),
        _menu("Chocolate Muffin", "Snacks", "Double chocolate muffin", 2.8, False, 12, 8),
        _menu("Blueberry Muffin", "Snacks", "Fresh blueberry muffin", 2.8, False, 10, 9),
        _menu("Cookie", "Snacks", "Chocolate chip cookie", 2, False, 20, 10),
        _menu("Crisps", "Quick Grab", "Assorted flavour crisps", 1.5, False, 25, 11),
        _menu("Fruit Cup", "Quick Grab", "Mixed fresh fruit", 3, False, 8, 12),
    ],
    "CoffeeWindows": [
        {"Title": "Early Break", "StartsAt": "09:50", "EndsAt": "10:05", "Cap": 15, "Active": True, "SortOrder": 1},
        {"Title": "Mid Break", "StartsAt": "10:05", "EndsAt": "10:20", "Cap": 15, "Active": True, "SortOrder": 2},
        {"Title": "Late Break", "StartsAt": "10:20", "EndsAt": "10:35", "Cap": 10, "Active": True, "SortOrder": 3},
    ],
    "CoffeeSettings": [
        {"Title": "MaxItemsPerOrder", "Amount": 10},
        {"Title": "MaxOrderTotal", "Amount": 250},
        {"Title": "DailySpendLimit", "Amount": 300},
        {"Title": "EnforceWindowCap", "Amount": 1},
    ],
}


# ---------------------------------------------------------------- builders

class Steps(dict):
    """Ordered actions. Each new step runs after the previous one unless `after` is given."""

    def add(self, name, action, after=None, when=("Succeeded",)):
        if after is None:
            after = [list(self)[-1]] if self else []
        elif isinstance(after, str):
            after = [after]
        self[name] = {"runAfter": {a: list(when) for a in after}, **action}
        return self


def only(name, action):
    return dict(Steps().add(name, action))


def compose(value):
    return {"type": "Compose", "inputs": value}


def select(source, shape):
    return {"type": "Select", "inputs": {"from": source, "select": shape}}


def query(source, where):
    return {"type": "Query", "inputs": {"from": source, "where": where}}


def variable(name, kind, value=None):
    item = {"name": name, "type": kind}
    if value is not None:
        item["value"] = value
    return {"type": "InitializeVariable", "inputs": {"variables": [item]}}


def assign(name, value):
    return {"type": "SetVariable", "inputs": {"name": name, "value": value}}


def condition(test, yes, no=None):
    return {"type": "If", "expression": {"equals": [test, True]}, "actions": yes, "else": {"actions": no or {}}}


def each(source, actions):
    return {"type": "Foreach", "foreach": source, "operationOptions": "Sequential", "actions": actions}


def until(test, actions):
    return {"type": "Until", "expression": test, "limit": {"count": 10, "timeout": "PT1M"}, "actions": actions}


def connector(api, operation, parameters):
    return {"type": "OpenApiConnection", "inputs": {
        "parameters": parameters,
        "host": {"apiId": f"/providers/Microsoft.PowerApps/apis/{api}", "connectionName": api, "operationId": operation},
        "authentication": "@parameters('$authentication')"}}


def sharepoint(method, uri, body=None, headers=None):
    params = {
        "dataset": "{SITE_URL}",
        "parameters/method": method,
        "parameters/uri": uri,
        "parameters/headers": {"Accept": PLAIN, "Content-Type": PLAIN, **(headers or {})},
    }
    if body is not None:
        params["parameters/body"] = body
    return connector("shared_sharepointonline", "HttpRequest", params)


def items_uri(name, rest=""):
    return f"_api/web/lists/getbytitle('{name}')/items{rest}"


def merge(name, item_id, body, etag):
    return sharepoint("POST", items_uri(name, f"(@{{{item_id}}})"), body,
                      {"X-HTTP-Method": "MERGE", "IF-MATCH": etag})


def respond(value):
    return {"type": "Response", "kind": "PowerApp", "inputs": {
        "statusCode": 200, "body": {"result": value},
        "schema": {"type": "object", "additionalProperties": {}, "properties": {
            "result": {"title": "result", "type": "string",
                       "x-ms-content-hint": "TEXT", "x-ms-dynamically-added": True}}}}}


def whole(expr):
    """Round a number expression to an integer without relying on int() accepting decimals."""
    return f"int(formatNumber({expr}, '0', 'en-US'))"


def total(action):
    """Sum an array of numbers. The expression language has no sum(), so this goes through XPath."""
    return whole("xpath(xml(json(concat('{\"r\":{\"v\":', string(body('" + action + "')), '}}'))), 'sum(/r/v)')")


def money(cents):
    return f"concat('¥', formatNumber(mul({cents}, 0.01), '0.00', 'en-US'))"


def first_problem(checks):
    """Nested if() returning the message of the first failing check, or an empty string."""
    out = "''"
    for test, message in reversed(checks):
        out = f"if({test}, {message}, {out})"
    return "@" + out


def definition(trigger, steps):
    return {
        "$schema": "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#",
        "contentVersion": "1.0.0.0",
        "parameters": {"$connections": {"defaultValue": {}, "type": "Object"},
                       "$authentication": {"defaultValue": {}, "type": "SecureObject"}},
        "triggers": {"manual": trigger},
        "actions": dict(steps),
    }


APP_TRIGGER = {"type": "Request", "kind": "PowerAppV2", "inputs": {"schema": {
    "type": "object", "required": ["text"], "properties": {"text": {
        "title": "request", "type": "string", "description": "Request as JSON",
        "x-ms-content-hint": "TEXT", "x-ms-dynamically-added": True}}}}}


def caller_steps(**variables):
    """Who is calling. The platform sets these headers, so the app cannot fake them.

    Variables come first: the closing steps read them even when the request is unreadable.
    """
    headers = "triggerOutputs()?['headers']"
    steps = Steps()
    for name, (kind, value) in variables.items():
        steps.add(f"Start_{name}", variable(name, kind, value))
    return (steps
            .add("Email", compose(f"@toLower(coalesce({headers}?['x-ms-user-email'], ''))"))
            .add("Full_name", compose(f"@base64ToString(coalesce({headers}?['x-ms-user-name-encoded'], ''))"))
            .add("Request", compose("@json(triggerBody()?['text'])"))
            .add("Today", compose(f"@convertFromUtc(utcNow(), '{TIME_ZONE}', 'yyyy-MM-dd')")))


IS_STAFF = "greater(length(coalesce(body('Read_staff')?['value'], json('[]'))), 0)"


def read_staff():
    return sharepoint("GET", items_uri(
        "CoffeeStaff", "?$select=Id&$top=1&$filter=Email eq '@{replace(outputs('Email'), '''', '''''')}'"))


def add_stock(source):
    """Put stock back. Retries when someone else changed the same item in between.

    The Foreach that uses this must be called Return_stock.
    """
    item = "items('Return_stock')"
    attempt = (Steps()
               .add("Read_return", sharepoint("GET", items_uri("CoffeeMenu", f"(@{{{item}?['id']}})?$select=Id,Stock"),
                                              headers={"Accept": WITH_ETAG}))
               .add("Write_return", merge(
                   "CoffeeMenu", f"{item}?['id']",
                   "{\"Stock\": @{add(" + whole("coalesce(body('Read_return')?['Stock'], 0)") + f", int({item}?['qty']))}}}}",
                   "@{body('Read_return')?['odata.etag']}"))
               .add("Note_return", assign(
                   "Attempt", "@if(equals(actions('Write_return')?['status'], 'Succeeded'), 'ok', 'retry')"), when=ANY_END))
    return each(source, dict(Steps()
                             .add("Start_return", assign("Attempt", "retry"))
                             .add("Try_return", until("@equals(variables('Attempt'), 'ok')", dict(attempt)))))


# ---------------------------------------------------------------- flows

ACTIVE = "contains(json('[\"confirmed\",\"preparing\",\"ready\"]'), item()?['Status'])"
NO_ROWS = "json('[]')"


def get_state():
    """Everything the app shows. `mode` is full, mine, queue or history."""
    s = caller_steps()
    s.add("Mode", compose("@coalesce(outputs('Request')?['mode'], 'full')"))
    s.add("Day", compose("@if(empty(coalesce(outputs('Request')?['date'], '')), outputs('Today'), outputs('Request')?['date'])"))
    reads = (Steps()
             .add("Read_menu", sharepoint("GET", items_uri(
                 "CoffeeMenu", "?$select=Id,Title,Category,Details,Price,MadeToOrder,Stock,Available&$orderby=SortOrder&$top=500")), after=[])
             .add("Read_windows", sharepoint("GET", items_uri(
                 "CoffeeWindows", "?$select=Id,Title,StartsAt,EndsAt,Cap,Active&$orderby=SortOrder&$top=100")), after=[]))
    s.add("Load_menu", condition("@equals(outputs('Mode'), 'full')", dict(reads)))
    s.add("Check_staff", condition("@contains(json('[\"full\",\"queue\"]'), outputs('Mode'))", only("Read_staff", read_staff())))
    s.add("Order_filter", compose(
        "@if(equals(outputs('Mode'), 'history'), "
        "concat('StudentEmail eq ''', replace(outputs('Email'), '''', ''''''), '''&$top=50'), "
        "concat('BusinessDate eq ''', replace(outputs('Day'), '''', ''), '''&$top=2000'))"))
    s.add("Read_orders", sharepoint("GET", items_uri(
        "CoffeeOrders", "?$select=Id,Title,BusinessDate,StudentEmail,StudentName,WindowId,WindowName,Payment,Status,ItemsText,"
        "ItemsJson,TotalCents,MadeToOrderQty,PickupCode,Slot,Notes,CancelReason,CancelNote&$orderby=Id desc"
        "&$filter=@{outputs('Order_filter')}")))
    s.add("Mine", query("@body('Read_orders')?['value']", "@equals(toLower(item()?['StudentEmail']), outputs('Email'))"))
    s.add("Active", query("@body('Read_orders')?['value']", "@" + ACTIVE))
    # Only counts leave the flow here, so students never see each other's orders.
    s.add("Window_load", select("@body('Active')", {"w": "@item()?['WindowId']", "q": "@item()?['MadeToOrderQty']"}))
    s.add("State", compose({
        "mode": "@outputs('Mode')",
        "date": "@outputs('Day')",
        "isStaff": f"@{IS_STAFF}",
        "menu": f"@coalesce(body('Read_menu')?['value'], {NO_ROWS})",
        "windows": f"@coalesce(body('Read_windows')?['value'], {NO_ROWS})",
        "load": "@body('Window_load')",
        "mine": "@body('Mine')",
        "queue": f"@if({IS_STAFF}, body('Read_orders')?['value'], {NO_ROWS})",
    }))
    s.add("Respond", respond("@{string(outputs('State'))}"))
    return definition(APP_TRIGGER, s)


def place_order():
    s = caller_steps(StockProblem=("string", None), Attempt=("string", None), Reserved=("array", []), OrderId=("integer", 0))
    window_id = "int(coalesce(outputs('Request')?['windowId'], 0))"
    reads = {
        "Read_menu": items_uri("CoffeeMenu", "?$select=Id,Title,Price,MadeToOrder,Stock,Available&$top=500"),
        "Read_settings": items_uri("CoffeeSettings", "?$select=Title,Amount&$top=100"),
        "Read_window": items_uri("CoffeeWindows", f"?$select=Id,Title,Cap,Active&$filter=Id eq @{{{window_id}}}"),
        "Read_orders": items_uri("CoffeeOrders", "?$select=StudentEmail,WindowId,Status,TotalCents,MadeToOrderQty&$top=2000"
                                                 "&$filter=BusinessDate eq '@{outputs('Today')}'"),
    }
    for name, uri in reads.items():
        s.add(name, sharepoint("GET", uri), after="Today")

    # Turn the lists into lookup objects so each cart line can find its own item.
    s.add("Menu_pairs", select("@body('Read_menu')?['value']",
                               "@concat('\"', string(item()?['Id']), '\":', string(item()))"), after=list(reads))
    s.add("Menu_by_id", compose("@json(concat('{', join(body('Menu_pairs'), ','), '}'))"))
    s.add("Setting_pairs", select("@body('Read_settings')?['value']",
                                  "@concat('\"', item()?['Title'], '\":', string(item()?['Amount']))"))
    s.add("Settings", compose("@json(concat('{', join(body('Setting_pairs'), ','), '}'))"))
    found = "outputs('Menu_by_id')?[string(item()?['id'])]"
    made = f"coalesce({found}?['MadeToOrder'], false)"
    s.add("Lines", select(f"@coalesce(outputs('Request')?['items'], {NO_ROWS})", {
        "id": "@int(item()?['id'])",
        "qty": "@int(item()?['qty'])",
        "name": f"@coalesce({found}?['Title'], 'An item')",
        "cents": "@" + whole(f"mul(coalesce({found}?['Price'], 0), 100)"),
        "premade": f"@not({made})",
        "counted": f"@and(not({made}), not(equals({found}?['Stock'], null)))",
        "available": f"@coalesce({found}?['Available'], false)",
    }))
    s.add("Ids", select("@body('Lines')", "@item()?['id']"))
    s.add("Quantities", select("@body('Lines')", "@item()?['qty']"))
    s.add("Line_cents", select("@body('Lines')", "@mul(item()?['cents'], item()?['qty'])"))
    s.add("Fresh_quantities", select("@body('Lines')", "@if(item()?['premade'], 0, item()?['qty'])"))
    s.add("Bad_quantities", query("@body('Lines')", "@less(item()?['qty'], 1)"))
    s.add("Unavailable", query("@body('Lines')", "@not(item()?['available'])"))
    s.add("My_orders", query("@body('Read_orders')?['value']",
                             "@and(equals(toLower(item()?['StudentEmail']), outputs('Email')), not(equals(item()?['Status'], 'cancelled')))"))
    s.add("My_cents", select("@body('My_orders')", "@item()?['TotalCents']"))
    s.add("Window_orders", query("@body('Read_orders')?['value']", f"@and(equals(item()?['WindowId'], {window_id}), {ACTIVE})"))
    s.add("Window_quantities", select("@body('Window_orders')", "@item()?['MadeToOrderQty']"))
    s.add("Totals", compose({
        "cents": "@" + total("Line_cents"),
        "items": "@" + total("Quantities"),
        "fresh": "@" + total("Fresh_quantities"),
        "spent": "@" + total("My_cents"),
        "windowLoad": "@" + total("Window_quantities"),
    }))

    def tot(key):
        return f"outputs('Totals')?['{key}']"

    def setting(key, default):
        return f"coalesce(outputs('Settings')?['{key}'], {default})"

    window = "first(body('Read_window')?['value'])"
    max_items = setting("MaxItemsPerOrder", 10)
    max_cents = f"mul({setting('MaxOrderTotal', 250)}, 100)"
    daily_cents = f"mul({setting('DailySpendLimit', 300)}, 100)"
    s.add("Problem", compose(first_problem([
        ("empty(outputs('Email'))", "'Your account could not be identified.'"),
        ("equals(length(body('Lines')), 0)", "'Your cart is empty.'"),
        ("not(contains(json('[\"student-card\",\"pay-at-collect\"]'), coalesce(outputs('Request')?['payment'], '')))",
         "'Choose a payment method.'"),
        ("greater(length(body('Bad_quantities')), 0)", "'Every quantity must be at least 1.'"),
        ("less(length(union(body('Ids'), body('Ids'))), length(body('Ids')))", "'The same item is listed twice.'"),
        ("greater(length(body('Unavailable')), 0)", "concat(coalesce(first(body('Unavailable'))?['name'], ''), ' is not available.')"),
        (f"greater({tot('items')}, {max_items})", f"concat('Orders are limited to ', string({max_items}), ' items.')"),
        (f"greater({tot('cents')}, {max_cents})", f"concat('Orders are limited to ', {money(max_cents)}, '.')"),
        (f"greater(add({tot('spent')}, {tot('cents')}), {daily_cents})",
         f"concat('This goes over the daily limit of ', {money(daily_cents)}, '. Already ordered today: ', {money(tot('spent'))}, '.')"),
        (f"not(coalesce({window}?['Active'], false))", "'That pickup window is closed.'"),
        (f"and(greater({tot('fresh')}, 0), greaterOrEquals({tot('windowLoad')}, coalesce({window}?['Cap'], 0)), "
         f"equals({setting('EnforceWindowCap', 1)}, 1))", "'That pickup window is full. Please choose another.'"),
    ])))

    # Take stock one item at a time. IF-MATCH makes SharePoint reject the write if anyone else
    # changed the item since it was read, so two orders can never take the same last item.
    item = "items('Reserve_stock')"
    stock = whole("coalesce(body('Read_stock')?['Stock'], 0)")
    take = (Steps()
            .add("Write_stock", merge("CoffeeMenu", f"{item}?['id']",
                                      "{\"Stock\": @{sub(" + stock + f", {item}?['qty'])}}}}",
                                      "@{body('Read_stock')?['odata.etag']}"))
            .add("Note_write", assign(
                "Attempt", "@if(equals(actions('Write_stock')?['status'], 'Succeeded'), 'ok', 'retry')"), when=ANY_END))
    attempt = (Steps()
               .add("Read_stock", sharepoint("GET", items_uri("CoffeeMenu", f"(@{{{item}?['id']}})?$select=Id,Stock,Available"),
                                             headers={"Accept": WITH_ETAG}))
               .add("Enough", condition(
                   f"@and(coalesce(body('Read_stock')?['Available'], false), greaterOrEquals({stock}, {item}?['qty']))",
                   dict(take), only("Note_out", assign("Attempt", "out")))))
    one = (Steps()
           .add("Start_item", assign("Attempt", "retry"))
           .add("Try_item", until("@not(equals(variables('Attempt'), 'retry'))", dict(attempt)))
           .add("Item_result", condition(
               "@equals(variables('Attempt'), 'ok')",
               only("Remember_item", {"type": "AppendToArrayVariable", "inputs": {
                   "name": "Reserved", "value": {"id": f"@{item}?['id']", "qty": f"@{item}?['qty']"}}}),
               only("Set_problem", assign("StockProblem", (
                   f"@concat({item}?['name'], if(equals(variables('Attempt'), 'out'), "
                   "' does not have enough stock left.', ' is very busy right now. Please try again.'))")))), when=ANY_END))
    s.add("Counted_lines", query(f"@if(empty(outputs('Problem')), body('Lines'), {NO_ROWS})", "@item()?['counted']"))
    s.add("Reserve_stock", each("@body('Counted_lines')",
                                only("If_no_problem", condition("@empty(variables('StockProblem'))", dict(one)))))

    s.add("Item_texts", select("@body('Lines')", "@concat(string(item()?['qty']), 'x ', item()?['name'])"), when=("Succeeded", "Failed"))
    s.add("Letter", compose("@substring('ABCDEFGHIJKLMNOPQRSTUVWXYZ', mod(dayOfYear(outputs('Today')), 26), 1)"))
    # SharePoint IDs are unique, so they give safe order numbers without a shared counter.
    number = "concat(coalesce(outputs('Letter'), ''), formatNumber(mod(variables('OrderId'), 1000), '000', 'en-US'))"
    save = (Steps()
            .add("New_order", compose({
                "Title": "@outputs('Letter')",
                "BusinessDate": "@outputs('Today')",
                "StudentEmail": "@outputs('Email')",
                "StudentName": "@if(empty(outputs('Full_name')), outputs('Email'), outputs('Full_name'))",
                "WindowId": f"@{window}?['Id']",
                "WindowName": f"@{window}?['Title']",
                "Payment": "@outputs('Request')?['payment']",
                "Status": "confirmed",
                "ItemsText": "@join(body('Item_texts'), ', ')",
                "ItemsJson": "@string(body('Lines'))",
                "TotalCents": f"@{tot('cents')}",
                "MadeToOrderQty": f"@{tot('fresh')}",
                "Notes": "@coalesce(outputs('Request')?['notes'], '')",
            }))
            .add("Save_order", sharepoint("POST", items_uri("CoffeeOrders"), "@{string(outputs('New_order'))}"))
            .add("Keep_id", assign("OrderId", "@body('Save_order')?['Id']"))
            .add("Number_order", merge("CoffeeOrders", "variables('OrderId')", "{\"Title\": \"@{" + number + "}\"}", "*")))
    s.add("Create_order", condition("@and(empty(outputs('Problem')), empty(variables('StockProblem')))", dict(save)))
    s.add("Undo_if_not_saved", condition("@equals(variables('OrderId'), 0)",
                                         only("Return_stock", add_stock("@variables('Reserved')"))), when=ANY_END)
    saved = "greater(variables('OrderId'), 0)"
    s.add("Result", compose({
        "ok": f"@{saved}",
        "order": f"@if({saved}, {number}, '')",
        "error": f"@if({saved}, '', if(not(empty(outputs('Problem'))), outputs('Problem'), "
                 "if(not(empty(variables('StockProblem'))), variables('StockProblem'), 'The order could not be placed. Please try again.')))",
    }), when=ANY_END)
    s.add("Respond", respond("@{string(outputs('Result'))}"))
    return definition(APP_TRIGGER, s)


def update_order():
    """Staff move orders along. A student may only confirm pickup of their own ready order."""
    s = caller_steps(Attempt=("string", None))
    s.add("Read_staff", read_staff())
    s.add("Read_order", sharepoint("GET", items_uri(
        "CoffeeOrders", "?$select=Id,Title,StudentEmail,Status,ItemsJson&$filter=Id eq @{int(coalesce(outputs('Request')?['id'], 0))}"),
        headers={"Accept": WITH_ETAG}))
    s.add("Order", compose("@first(body('Read_order')?['value'])"))
    s.add("Next", compose("@coalesce(outputs('Request')?['status'], '')"))
    s.add("Move", compose("@concat(coalesce(outputs('Order')?['Status'], ''), '>', outputs('Next'))"))
    s.add("Read_ready", sharepoint("GET", items_uri("CoffeeOrders", "?$select=Slot&$top=500&$filter=Status eq 'ready'")))
    s.add("Used_slots", select("@body('Read_ready')?['value']", "@formatNumber(coalesce(item()?['Slot'], 0), '0', 'en-US')"))
    s.add("Free_slots", query(f"@range(1, {SLOT_COUNT})", "@not(contains(body('Used_slots'), string(item())))"))
    moves = ('["confirmed>preparing","preparing>ready","ready>collected",'
             '"confirmed>cancelled","preparing>cancelled","ready>cancelled"]')
    mine = "and(equals(toLower(coalesce(outputs('Order')?['StudentEmail'], '')), outputs('Email')), equals(outputs('Move'), 'ready>collected'))"
    reason = "coalesce(outputs('Request')?['reason'], '')"
    note = "trim(coalesce(outputs('Request')?['note'], ''))"
    cancelling = "equals(outputs('Next'), 'cancelled')"
    s.add("Problem", compose(first_problem([
        ("or(empty(outputs('Email')), equals(outputs('Order'), null))", "'Order not found.'"),
        (f"not(or({IS_STAFF}, {mine}))", "'Order not found.'"),
        (f"not(contains(json('{moves}'), outputs('Move')))", "'This order has already been updated.'"),
        (f"and({cancelling}, not(contains(json('[\"out-of-stock\",\"over-capacity\",\"other\"]'), {reason})))",
         "'Choose a reason for cancelling.'"),
        (f"and({cancelling}, equals({reason}, 'other'), empty({note}))", "'Add a note when the reason is Other.'"),
        ("and(equals(outputs('Next'), 'ready'), empty(body('Free_slots')))", "'All pickup slots are in use.'"),
    ])))
    letter = f"substring('{CODE_CHARS}', rand(0, {len(CODE_CHARS)}), 1)"
    s.add("Code", compose(f"@concat({letter}, {letter}, {letter}, {letter})"))
    slot = "string(coalesce(first(body('Free_slots')), 0))"
    write = (Steps()
             .add("Change", compose(
                 "@union(json(concat('{\"Status\":\"', outputs('Next'), '\"}')), "
                 "if(equals(outputs('Next'), 'ready'), json(concat('{\"PickupCode\":\"', outputs('Code'), '\",\"Slot\":', "
                 + slot + ", '}')), json('{}')), "
                 f"if({cancelling}, setProperty(setProperty(json('{{}}'), 'CancelReason', {reason}), 'CancelNote', {note}), json('{{}}')))"))
             .add("Write_order", merge("CoffeeOrders", "outputs('Order')?['Id']", "@{string(outputs('Change'))}",
                                       "@{outputs('Order')?['odata.etag']}")))
    s.add("Apply", condition("@empty(outputs('Problem'))", dict(write)))
    s.add("Saved", compose("@equals(actions('Write_order')?['status'], 'Succeeded')"), when=ANY_END)
    s.add("Result", compose({
        "ok": "@outputs('Saved')",
        "error": "@if(outputs('Saved'), '', if(empty(outputs('Problem')), "
                 "'This order has already been updated.', outputs('Problem')))",
    }))
    s.add("Respond", respond("@{string(outputs('Result'))}"))

    # The app has its answer by now. Stock and messages follow.
    s.add("Cancelled_lines", query(
        f"@if(and(outputs('Saved'), {cancelling}), json(coalesce(outputs('Order')?['ItemsJson'], '[]')), {NO_ROWS})",
        "@item()?['counted']"))
    s.add("Return_stock", add_stock("@body('Cancelled_lines')"))
    tell = (Steps()
            .add("Message", compose(
                f"@if({cancelling}, concat('was cancelled: ', if(empty({note}), replace({reason}, '-', ' '), {note})), "
                f"concat('is ready. Slot ', {slot}, ', pickup code ', outputs('Code')))"))
            .add("Send_message", connector("shared_teams", "PostMessageToConversation", {
                "poster": "Flow bot", "location": "Chat with Flow bot",
                "body/recipient": "@{outputs('Order')?['StudentEmail']}",
                "body/messageBody": "<p>Coffee Shop: order <b>#@{outputs('Order')?['Title']}</b> "
                                    "@{replace(replace(outputs('Message'), '&', '&amp;'), '<', '&lt;')}</p>"})))
    s.add("Tell_student", condition(
        "@and(outputs('Saved'), contains(json('[\"ready\",\"cancelled\"]'), outputs('Next')))", dict(tell)), when=ANY_END)
    return definition(APP_TRIGGER, s)


def setup():
    """Run once by hand. Creates the five lists, fills in the starting menu and adds you as staff."""
    s = Steps()
    s.add("Find_existing", sharepoint("GET", "_api/web/lists?$select=Title&$filter=startswith(Title,'Coffee')"))
    s.add("Stop_if_already_set_up", condition(
        "@greater(length(body('Find_existing')?['value']), 0)",
        only("Stop", {"type": "Terminate", "inputs": {"runStatus": "Failed", "runError": {
            "code": "AlreadySetUp", "message": "This site already has Coffee lists. Nothing was changed."}}})))
    s.add("Lists", compose([{"name": name, "fields": fields} for name, fields in LISTS.items()]))
    name = "@{items('Each_list')?['name']}"
    fields = (Steps()
              .add("Field_body", compose({"parameters": {"SchemaXml": "@items('Each_field')", "Options": 24}}))
              .add("Create_field", sharepoint("POST", f"_api/web/lists/getbytitle('{name}')/fields/createfieldasxml",
                                              "@{string(outputs('Field_body'))}")))
    s.add("Each_list", each("@outputs('Lists')", dict(
        Steps()
        .add("Create_list", sharepoint("POST", "_api/web/lists", f"{{\"Title\": \"{name}\", \"BaseTemplate\": 100}}"))
        .add("Each_field", each("@items('Each_list')?['fields']", dict(fields))))))
    s.add("Rows", compose([{"list": name, "row": row} for name, rows in SEED.items() for row in rows]))
    s.add("Each_row", each("@outputs('Rows')", only("Create_row", sharepoint(
        "POST", "_api/web/lists/getbytitle('@{items('Each_row')?['list']}')/items", "@{string(items('Each_row')?['row'])}"))))
    s.add("Who_am_I", sharepoint("GET", "_api/web/currentuser?$select=Title,Email"))
    s.add("Me", compose({"Title": "@body('Who_am_I')?['Title']", "Email": "@toLower(body('Who_am_I')?['Email'])"}))
    s.add("Add_me_as_staff", sharepoint("POST", items_uri("CoffeeStaff"), "@{string(outputs('Me'))}"))
    return definition({"type": "Request", "kind": "Button", "inputs": {"schema": {"type": "object", "properties": {}, "required": []}}}, s)


FLOWS = {
    "CoffeeSetup": (setup, ["shared_sharepointonline"]),
    "CoffeeGetState": (get_state, ["shared_sharepointonline"]),
    "CoffeePlaceOrder": (place_order, ["shared_sharepointonline"]),
    "CoffeeUpdateOrder": (update_order, ["shared_sharepointonline", "shared_teams"]),
}

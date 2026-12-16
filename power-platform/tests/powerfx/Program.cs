// Evaluates Power Fx formulas with Microsoft's own engine. One JSON request per input line, one JSON
// reply per output line. When a formula calls a flow, a {"call": ...} line is written and the next
// input line is taken as the flow's answer.
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.PowerFx;
using Microsoft.PowerFx.Types;

Console.OutputEncoding = new System.Text.UTF8Encoding(false);
Console.InputEncoding = new System.Text.UTF8Encoding(false);

var config = new PowerFxConfig(Features.PowerFxV1);
config.EnableJsonFunctions();
config.EnableSetFunction();
config.SymbolTable.EnableMutationFunctions();
config.AddFunction(new CallFlow());
var engine = new RecalcEngine(config);
var options = new ParserOptions { AllowsSideEffects = true };

string? line;
while ((line = Console.ReadLine()) != null)
{
    var request = JsonNode.Parse(line)!;
    var formula = (string)request["formula"]!;
    var reply = new JsonObject();
    try
    {
        if ((string?)request["define"] is string name)
        {
            engine.SetFormula(name, formula, (_, _) => { });
        }
        else if ((string?)request["variable"] is string variable)
        {
            engine.UpdateVariable(variable, engine.Eval(formula));
        }
        else
        {
            var check = engine.Check(formula, options);
            if (!check.IsSuccess)
            {
                reply["error"] = string.Join("; ", check.Errors.Where(e => !e.IsWarning).Select(e => e.ToString()));
            }
            else
            {
                var value = engine.Eval(formula, options: options);
                if (value is ErrorValue error) reply["error"] = string.Join("; ", error.Errors.Select(e => e.Message));
                else reply["value"] = ToJson(value);
            }
        }
    }
    catch (Exception e)
    {
        reply["error"] = e.GetType().Name + ": " + e.Message;
    }
    Console.WriteLine(reply.ToJsonString());
    Console.Out.Flush();
}

static string Css(System.Drawing.Color c) =>
    FormattableString.Invariant($"rgba({c.R},{c.G},{c.B},{c.A / 255.0})");

static JsonNode? ToJson(FormulaValue value) => value switch
{
    BlankValue or VoidValue => null,
    ColorValue c => Css(c.Value),
    TableValue t => new JsonArray(t.Rows.Select(r => r.IsValue ? ToJson(r.Value) : null).ToArray()),
    RecordValue r => new JsonObject(r.Fields.Select(f => KeyValuePair.Create(f.Name, ToJson(f.Value)))),
    _ => value.ToObject() switch
    {
        null => null,
        bool b => b,
        System.Drawing.Color c => Css(c),
        string s => s,
        double d => d,
        decimal m => (double)m,
        var other => other.ToString(),
    },
};

class CallFlow : ReflectionFunction
{
    public CallFlow() : base("CallFlow", RecordType.Empty().Add("result", FormulaType.String), FormulaType.String, FormulaType.String) { }

    public RecordValue Execute(StringValue name, StringValue text)
    {
        Console.WriteLine(new JsonObject { ["call"] = name.Value, ["text"] = text.Value }.ToJsonString());
        Console.Out.Flush();
        var answer = Console.ReadLine() ?? "";
        return FormulaValue.NewRecordFromFields(new NamedValue("result", FormulaValue.New(answer)));
    }
}

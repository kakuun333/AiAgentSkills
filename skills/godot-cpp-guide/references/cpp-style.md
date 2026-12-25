# C++ Coding Style

The following rules define the default style when no other project conventions exist, preserving the original godot-cpp-guide naming conventions, class structure, and Godot API usage. When maintaining other projects, existing AGENTS.md instructions, formatting settings, ABI, and public APIs take precedence. Do not perform bulk renaming or break compatibility solely to conform to a different style. When uncertain about the behavior of an API or macro, consult the godot-cpp version actually used by the project.

### 1. Class Structure

Order class methods and members in `.h` files as follows:

- Method order: `static` → `public` → `protected` → `private`
- Place member variables after methods, in the order `public` → `protected` → `private`
- Single-line methods may be defined directly in `.h`; implement all other methods in `.cpp`

Initialization:

- Do not explicitly initialize `godot::Ref<T>` to `nullptr`
- Initialize members only when their default values are unsafe; otherwise, rely on default construction

Overriding:

- When a method requires `override`, do not omit `virtual`

Attributes:

- Add `[[nodiscard]]` when necessary to emphasize the importance of return values
- Add `[[maybe_unused]]` when necessary to avoid unused-variable warnings

Keywords:

- Add `_FORCE_INLINE_` when necessary
- Add `_ALWAYS_INLINE_` when necessary

---

### 2. Naming Conventions

- Classes: PascalCase → `MyClass`
- Structs: PascalCase → `MyStruct`
- Methods: PascalCase → `MyMethod`
- Members: PascalCase → `MyMember`
- Enumerators: UPPER_SNAKE_CASE → `MY_ENUMERATOR`
- Booleans: `b` + PascalCase → `bIsActive`
- Enums: `E` + PascalCase → `EMyEnum`
- Use PascalCase for abbreviations in identifiers  
  Examples: `Http`, `Ui`, `Npc`, `Xp`, `UserId`

---

### 3. Coding Rules

- Prefer consistent brace initialization
- Use range-based for loops whenever applicable

- Place pointer and reference symbols directly after their types, with no intervening spaces:

```cpp
godot::Button* SomeFunc(const godot::String& SomeText);
```

- Use the `callable_mp` macro instead of `godot::Callable`:

```cpp
godot::Callable(this, "some_method") // Not recommended
callable_mp(this, &MyClass::SomeMethod) // Recommended
```

- If an enum must be bound to Godot, such as for `VARIANT_ENUM_CAST`, `BIND_ENUM_CONSTANT`, or `godot::ClassDB::bind_method`, use `enum EMyEnum`
- In all other cases, use `enum class EMyEnum`
- When an underlying type is required, use `uint8_t` or `uint16_t` according to the range of enumerator values

- Use uniform initialization for member variables:

```cpp
class MyClass
{
private:
    bool bMyBoolean{ false };
};
```

- When concatenating `godot::String` with C-style strings, use an explicit `godot::String` conversion if the overload is ambiguous in the current godot-cpp version. Follow the API of the version actually used by the project.

- Use `callable_mp()` instead of `call_deferred()`:

```cpp
call_deferred("my_func"); // Not recommended
callable_mp(this, &MyClass::MyFunc).call_deferred(); // Recommended
```

---

### 4. Memory Management Rules

- Use `godot::Ref<T>` for `Resource` objects
- Avoid owning objects through raw pointers
- Do not use `new` directly unless necessary

---

### 5. Namespace Rules

- Do not use `using namespace godot;`
- Explicitly qualify Godot types and functions with the `godot::` prefix

---

### 6. Method Binding

- Bind methods using `godot::ClassDB::bind_method`
- Use `snake_case` for method and parameter names in `godot::D_METHOD`

```cpp
godot::ClassDB::bind_method(godot::D_METHOD("some_method", "some_param"), &MyClass::SomeMethod);
```

- Use `snake_case` for the second and third arguments of `ADD_PROPERTY`

```cpp
ADD_PROPERTY(godot::PropertyInfo(godot::Variant::STRING_NAME, "Name", godot::PROPERTY_HINT_NONE, "", godot::PROPERTY_USAGE_DEFAULT), "set_name", "get_name");
```

- Use PascalCase for the second argument of `PropertyInfo`

```cpp
godot::PropertyInfo(godot::Variant::STRING_NAME, "Name", godot::PROPERTY_HINT_NONE, "", godot::PROPERTY_USAGE_DEFAULT)
```

---

### 7. Example Format

Classes that inherit from and are registered with Godot may use the following format, adapted to the actual base class and Godot version:

```cpp
class MyClass : public godot::GodotClass
{
    GDCLASS(MyClass, GodotClass);

protected:
    static void _bind_methods();
}
```

// Single-process benchmark bridge. One mapped program and one tier per run.
#include <cstring>
#include <executorch/extension/module/module.h>
#include <executorch/extension/tensor/tensor.h>
using namespace executorch::extension;
using executorch::runtime::EValue;
static std::unique_ptr<Module> program;
extern "C" int init_et(const char *path) {
  program = std::make_unique<Module>(path, Module::LoadMode::Mmap);
  return int(program->load());
}
extern "C" int shape_et(const char *name, int output, int i, int *dims) {
  auto meta = program->method_meta(name);
  if (!meta.ok())
    return -1;
  if (i < 0)
    return output ? meta->num_outputs() : meta->num_inputs();
  auto t = output ? meta->output_tensor_meta(i) : meta->input_tensor_meta(i);
  if (!t.ok() || t->sizes().size() > 12)
    return -1;
  dims[0] = int(t->scalar_type());
  std::copy(t->sizes().begin(), t->sizes().end(), dims + 1);
  return t->sizes().size();
}
extern "C" int run_et(const char *name, void **ptr, size_t *bytes) {
  auto meta = program->method_meta(name);
  if (!meta.ok())
    return -1;
  std::vector<TensorPtr> tensors;
  std::vector<EValue> args;
  for (size_t i = 0; i < meta->num_inputs(); ++i) {
    auto t = meta->input_tensor_meta(i);
    if (!t.ok() || t->nbytes() != bytes[i])
      return -2;
    auto s = t->sizes();
    tensors.push_back(
        make_tensor_ptr({s.begin(), s.end()}, ptr[i], t->scalar_type()));
    args.emplace_back(*tensors.back());
  }
  auto result = program->execute(name, args);
  if (!result.ok())
    return int(result.error());
  size_t i = args.size();
  for (auto &value : *result) {
    const auto &t = value.toTensor();
    if (t.nbytes() != bytes[i])
      return -3;
    std::memcpy(ptr[i], t.const_data_ptr(), bytes[i]);
    ++i;
  }
  return 0;
}

#include <threadpool.h>
extern "C" int configure_et() {
  auto pool = executorch::extension::threadpool::get_threadpool();
  if (pool->get_thread_count() != 3)
    pool->_unsafe_reset_threadpool(3);
  return pool->get_thread_count();
}
